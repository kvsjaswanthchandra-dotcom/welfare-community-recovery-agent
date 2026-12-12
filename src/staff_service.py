"""Backend for the Supervisor pages, including read-only system monitoring. (The Demo Admin role is retired.)

Goes in:   an open database connection and the user_id of the signed-in staff member.
Comes out: plain lists and dictionaries.

Every function first checks the user's role in the users table, so a page cannot be
opened by the wrong role even if the screen's state is changed by hand. Nothing here
writes to the database or the dataset. Case worker pages keep using
src/dashboard_data.py; this file only adds what the other two roles need.
"""

import sqlite3
from pathlib import Path

from pydantic import ValidationError

from src import dashboard_data as data
from src import database
from src.citizen_service import AccessDenied
from src.dashboard_data import OPEN_STATUSES, issue_title
from src.generate_data import SYNTHETIC_DIR
from src.schemes import SCHEMES_PATH, SchemeConfig, list_published_schemes, load_scheme_config
from src.validation import ISSUE_CATALOG_PATH, PROJECT_ROOT, SCHEME_RULES_PATH, load_json

SUPERVISOR, DEMO_ADMIN, CASE_WORKER = "SUPERVISOR", "DEMO_ADMIN", "CASE_WORKER"
TABLES = ["applicants", "users", "applications", "documents", "stage_events",
          "issues", "recovery_actions", "llm_calls", "audit_log"]
CONFIG_FILES = [SCHEME_RULES_PATH, SCHEMES_PATH, ISSUE_CATALOG_PATH, data.DELAY_REASONS_PATH,
                data.DEMO_SETTINGS_PATH]
DATASET_FILES = ["users", "applicants", "applications", "documents", "stage_events", "cases"]
OVERDUE = "WF_STAGE_OVERDUE"
UNEXPLAINED = "WF_STALL_UNEXPLAINED"


def require_role(db: sqlite3.Connection, user_id: int, role: str) -> sqlite3.Row:
    row = db.execute("SELECT * FROM users WHERE user_id = ? AND role = ?",
                     (user_id, role)).fetchone()
    if row is None:
        raise AccessDenied(f"This page is only for the {role.replace('_', ' ').title()} role.")
    return row


def list_users_by_role(db: sqlite3.Connection, role: str) -> list[dict]:
    """For the demo role selector. There are no passwords."""
    return [{"user_id": r["user_id"], "name": r["display_name"]} for r in db.execute(
        "SELECT user_id, display_name FROM users WHERE role = ? ORDER BY user_id", (role,))]


# --- supervisor ---------------------------------------------------------------------


def supervisor_overview(db: sqlite3.Connection, user_id: int) -> dict:
    require_role(db, user_id, SUPERVISOR)
    overview = data.get_overview(db)
    marks = ",".join("?" for _ in OPEN_STATUSES)
    overview["actions_pending_approval"] = db.execute(
        "SELECT COUNT(*) FROM recovery_actions r JOIN issues i USING (issue_id) "
        f"WHERE r.approval_status = 'PENDING' AND r.completed_at IS NULL "
        f"AND i.status IN ({marks})", OPEN_STATUSES).fetchone()[0]
    return overview


def list_all_applications(db: sqlite3.Connection, user_id: int, **filters) -> list[dict]:
    require_role(db, user_id, SUPERVISOR)
    return data.list_queue(db, issue_status="All", **filters)


def overdue_cases(db: sqlite3.Connection, user_id: int) -> list[dict]:
    """Applications with an open overdue issue. An unexplained one has a second issue."""
    require_role(db, user_id, SUPERVISOR)
    marks = ",".join("?" for _ in OPEN_STATUSES)
    unexplained = {r[0] for r in db.execute(
        f"SELECT application_id FROM issues WHERE issue_code = ? AND status IN ({marks})",
        (UNEXPLAINED, *OPEN_STATUSES))}
    rows = []
    for r in db.execute(
            f"SELECT * FROM issues WHERE issue_code = ? AND status IN ({marks}) "
            "ORDER BY application_id", (OVERDUE, *OPEN_STATUSES)):
        stage = db.execute("SELECT stage FROM stage_events WHERE event_id = ?",
                           (r["event_id"],)).fetchone()
        rows.append({
            "application_id": r["application_id"],
            "stage": stage["stage"] if stage else "Unknown",
            "owner": r["owner"],
            "reason_recorded": r["application_id"] not in unexplained,
            "detail": r["evidence"],
            "detected": r["detected_at"][:10],
        })
    return rows


def priority_one_cases(db: sqlite3.Connection, user_id: int) -> list[dict]:
    """Open P1 issues. The database has no escalation record, so P1 is the nearest signal."""
    require_role(db, user_id, SUPERVISOR)
    marks = ",".join("?" for _ in OPEN_STATUSES)
    return [{"application_id": r["application_id"], "issue": issue_title(r["issue_code"]),
             "code": r["issue_code"], "owner": r["owner"], "status": r["status"],
             "detected": r["detected_at"][:10]}
            for r in db.execute(
                f"SELECT * FROM issues WHERE priority = 'P1' AND status IN ({marks}) "
                "ORDER BY application_id, issue_id", OPEN_STATUSES)]


def workload(db: sqlite3.Connection, user_id: int) -> dict:
    require_role(db, user_id, SUPERVISOR)
    workers = []
    for w in db.execute("SELECT user_id, display_name FROM users WHERE role = 'CASE_WORKER' "
                        "ORDER BY user_id"):
        def count(where: str) -> int:
            return db.execute("SELECT COUNT(*) FROM recovery_actions WHERE "
                              f"assigned_to_user_id = ? AND {where}", (w["user_id"],)).fetchone()[0]
        workers.append({
            "case_worker": w["display_name"],
            "assigned": count("1=1"),
            "pending_approval": count("approval_status = 'PENDING' AND completed_at IS NULL"),
            "approved_not_done": count("approval_status = 'APPROVED' AND completed_at IS NULL"),
            "completed": count("completed_at IS NOT NULL"),
        })
    unassigned = db.execute(
        "SELECT COUNT(*) FROM recovery_actions WHERE assigned_to_user_id IS NULL "
        "AND completed_at IS NULL").fetchone()[0]
    marks = ",".join("?" for _ in OPEN_STATUSES)
    by_owner = [{"owner": r["owner"], "open_issues": r["n"]} for r in db.execute(
        f"SELECT owner, COUNT(*) AS n FROM issues WHERE status IN ({marks}) "
        "GROUP BY owner ORDER BY n DESC", OPEN_STATUSES)]
    return {"workers": workers, "unassigned_actions": unassigned, "open_issues_by_owner": by_owner}


def audit_events(db: sqlite3.Connection, user_id: int, event_type: str | None = None) -> dict:
    require_role(db, user_id, SUPERVISOR)
    types = [r[0] for r in db.execute("SELECT DISTINCT event_type FROM audit_log ORDER BY 1")]
    sql = ("SELECT a.*, u.display_name FROM audit_log a "
           "LEFT JOIN users u ON u.user_id = a.user_id")
    args: tuple = ()
    if event_type:
        sql, args = sql + " WHERE a.event_type = ?", (event_type,)
    rows = db.execute(sql + " ORDER BY a.created_at DESC, a.audit_id DESC", args).fetchall()
    return {"event_types": types, "rows": [{
        "when": r["created_at"].replace("T", " "), "user": r["display_name"] or "System",
        "application_id": r["application_id"] or "—", "event": r["event_type"],
        "details": r["details"]} for r in rows]}


# --- system monitoring (Supervisor) ---------------------------------------------------------------------


def system_overview(db: sqlite3.Connection, user_id: int) -> dict:
    require_role(db, user_id, SUPERVISOR)
    config = load_scheme_config()
    return {
        "table_counts": {t: db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES},
        "users_by_role": {r["role"]: r["n"] for r in db.execute(
            "SELECT role, COUNT(*) AS n FROM users WHERE role <> 'DEMO_ADMIN' GROUP BY role ORDER BY role")},
        "published_schemes": len(list_published_schemes(config)),
        "legacy_schemes": len(config.legacy_schemes),
        "scheme_config_approved": config.approval.status == "APPROVED",
        "demo_date": data.demo_date(),
    }


def demo_clock(db: sqlite3.Connection, user_id: int) -> dict:
    require_role(db, user_id, SUPERVISOR)
    settings = load_json(data.DEMO_SETTINGS_PATH)
    newest = db.execute("SELECT MAX(occurred_at) FROM stage_events").fetchone()[0]
    return {"demo_date": settings["demo_date"], "notice": settings.get("notice", ""),
            "latest_stage_event": newest[:10] if newest else None}


def dataset_status(db: sqlite3.Connection, user_id: int) -> dict:
    """Rows in each dataset file against rows loaded in the database."""
    require_role(db, user_id, SUPERVISOR)
    files, cases = [], []
    for name in DATASET_FILES:
        path = SYNTHETIC_DIR / f"{name}.json"
        rows = load_json(path) if path.exists() else None
        files.append({"file": f"data/synthetic/{name}.json",
                      "rows": len(rows) if rows is not None else None})
        if name == "cases" and rows:
            cases = rows
    by_use_case: dict[str, int] = {}
    for c in cases:
        label = f"{c['use_case']}. {c['use_case_name']}"
        by_use_case[label] = by_use_case.get(label, 0) + 1
    loaded = {r[0] for r in db.execute("SELECT application_id FROM applications")}
    ids = {c["application_id"] for c in cases}
    return {"files": files, "use_cases": by_use_case, "dataset_applications": len(ids),
            "loaded_from_dataset": len(ids & loaded), "added_since": len(loaded - ids)}


def run_dataset_checks(db: sqlite3.Connection, user_id: int) -> dict[str, bool]:
    """The same checks as 'python -m src.seed'. Read-only."""
    require_role(db, user_id, SUPERVISOR)
    from src.seed import verify
    return verify(db)


def list_demo_users(db: sqlite3.Connection, user_id: int) -> list[dict]:
    require_role(db, user_id, SUPERVISOR)
    return [{"user_id": r["user_id"], "name": r["display_name"], "role": r["role"],
             "applicant_id": r["applicant_id"] or "—",
             "applications": r["n"] if r["applicant_id"] else None}
            for r in db.execute(
                "SELECT u.*, (SELECT COUNT(*) FROM applications a "
                "WHERE a.applicant_id = u.applicant_id) AS n FROM users u ORDER BY u.user_id")]


def system_health(db: sqlite3.Connection, user_id: int) -> dict:
    require_role(db, user_id, SUPERVISOR)
    path = Path(database.DATABASE_PATH)
    config = []
    for p in CONFIG_FILES:
        try:
            content = load_json(p)
            if p == SCHEMES_PATH:
                SchemeConfig.model_validate(content)  # the catalogue must also pass its checks
            state = "OK"
        except FileNotFoundError:
            state = "Missing"
        except ValidationError:
            state = "Fails the scheme checks"
        except ValueError:
            state = "Not valid JSON"
        config.append({"file": str(p.relative_to(PROJECT_ROOT)).replace("\\", "/"), "state": state})
    return {
        "database_file": path.name,
        "database_kb": round(path.stat().st_size / 1024) if path.exists() else None,
        "integrity": db.execute("PRAGMA integrity_check").fetchone()[0],
        "foreign_key_problems": len(db.execute("PRAGMA foreign_key_check").fetchall()),
        "ai_calls_recorded": db.execute("SELECT COUNT(*) FROM llm_calls").fetchone()[0],
        "config": config,
    }
