"""Read-only queries for the Streamlit dashboard.

Goes in:   an open database connection (see open_database) and the user's filters.
Comes out: plain lists and dictionaries. Nothing here imports Streamlit, so it can be
           tested without a browser.

This file never runs a check. Issues and recovery actions are read exactly as
src/issue_service.py saved them, so the screen cannot disagree with the rules.
Personal details are limited: names are shortened, mobile numbers are masked, and the
date of birth and bank numbers are never read.
"""

import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from src import app_mode, database
from src.issue_service import CATALOG
from src.monitor import current_stage_events
from src.schemes import all_stage_names
from src.validation import PROJECT_ROOT, load_json

CASES_PATH = PROJECT_ROOT / "data" / "synthetic" / "cases.json"
DELAY_REASONS_PATH = PROJECT_ROOT / "data" / "config" / "delay_reasons.json"
DEMO_SETTINGS_PATH = PROJECT_ROOT / "data" / "config" / "demo_settings.json"

PRIORITIES = ["P1", "P2", "P3", "P4"]
OPEN_STATUSES = ("OPEN", "AWAITING_VERIFICATION")
NOT_IN_DEMO_SET = "Not linked to a use case"
NOT_RECORDED = "Not recorded"

# The three choices of the issue status filter.
ISSUE_STATUS_CHOICES = ["Open", "Resolved", "All"]


class DatabaseUnavailable(Exception):
    """The database is missing or does not have the expected tables."""


def open_database() -> sqlite3.Connection:
    """Open the real database, or explain why that is not possible."""
    path = Path(database.DATABASE_PATH)
    # connect() would quietly create an empty file, so check first.
    if not path.exists():
        raise DatabaseUnavailable(f"The database file {path.name} was not found.")
    try:
        connection = database.connect(path)
        connection.execute("SELECT 1 FROM applications LIMIT 1")
        connection.execute("SELECT 1 FROM issues LIMIT 1")
    except sqlite3.Error as error:
        raise DatabaseUnavailable("The database could not be read.") from error  # details stay in the log
    if app_mode.is_demo() and not database.is_demo_database(connection):
        connection.close()  # demo mode never opens a database that was not built for the demo
        raise DatabaseUnavailable("Demo mode only opens the separate demo database. Remove WELFARE_DB_PATH or "
                                  "point it at a demo database, or switch demo mode off.")
    return connection


def database_session():
    """Use as: with database_session() as db. The connection is always closed."""
    return closing(open_database())


# --- small helpers ------------------------------------------------------------------


def issue_title(code: str) -> str:
    return CATALOG.get(code, {}).get("title", code)


def mask_name(name: str) -> str:
    """'Aaravi Demoraju' becomes 'Aaravi D.'"""
    parts = name.split()
    return f"{parts[0]} {parts[-1][0]}." if len(parts) > 1 else name


def mask_mobile(mobile: str) -> str:
    return "*" * max(len(mobile) - 2, 0) + mobile[-2:]


def demo_date() -> str:
    return load_json(DEMO_SETTINGS_PATH)["demo_date"]


def use_case_map() -> dict[str, str]:
    """Application ID -> use case label. This comes from the demo dataset's answer key,
    because the database has no use case column."""
    if not CASES_PATH.exists():
        return {}
    return {c["application_id"]: f"{c['use_case']}. {c['use_case_name']}"
            for c in load_json(CASES_PATH)}


def use_case_options() -> list[str]:
    return sorted(set(use_case_map().values()))


def stage_options() -> list[str]:
    return all_stage_names()


def _status_matches(status: str, choice: str) -> bool:
    if choice == "Open":
        return status in OPEN_STATUSES
    if choice == "Resolved":
        return status == "RESOLVED"
    return True


def _group(rows, key: str) -> dict[str, list]:
    grouped = defaultdict(list)
    for row in rows:
        grouped[row[key]].append(row)
    return grouped


def _user_role(db: sqlite3.Connection, user_id: int | None) -> str:
    """Verify the user has a staff dashboard role in the database."""
    from src.citizen_service import AccessDenied
    if user_id is None:
        raise AccessDenied("Authentication is required to view case data.")
    row = db.execute("SELECT role FROM users WHERE user_id = ?", (user_id,)).fetchone()
    if row is None or row["role"] not in ("CASE_WORKER", "SUPERVISOR"):
        raise AccessDenied("Only case workers and supervisors can access case dashboards.")
    return row["role"]


def _assignee_map(db: sqlite3.Connection) -> dict[str, int | None]:
    """application_id -> assigned case_worker_id, matching case_service.assignee()."""
    owners: dict[str, int | None] = {}
    for row in db.execute(
        "SELECT i.application_id, r.assigned_to_user_id FROM recovery_actions r "
        "JOIN issues i USING (issue_id) "
        "JOIN users u ON u.user_id = r.assigned_to_user_id AND u.role = 'CASE_WORKER' "
        "ORDER BY r.action_id"
    ):
        owners.setdefault(row["application_id"], row["assigned_to_user_id"])
    for row in db.execute("SELECT application_id, case_worker_id FROM case_assignments"):
        owners[row["application_id"]] = row["case_worker_id"]
    return owners


def _visible_applications(db: sqlite3.Connection, user_id: int) -> tuple[str, set[str] | None]:
    """Return (role, allowed_application_ids). None means global Supervisor visibility."""
    role = _user_role(db, user_id)
    if role == "SUPERVISOR":
        return role, None
    owners = _assignee_map(db)
    return role, {app_id for app_id, owner in owners.items() if owner == user_id}


# --- C. case details ----------------------------------------------------------------


def application_ids(db: sqlite3.Connection, user_id: int) -> list[str]:
    _, allowed = _visible_applications(db, user_id)
    ids = [r[0] for r in db.execute("SELECT application_id FROM applications ORDER BY 1")]
    return ids if allowed is None else [app_id for app_id in ids if app_id in allowed]


def _load_case(db: sqlite3.Connection, application_id: str) -> dict | None:
    """Assemble case details without auth checks; callers must authorize first."""
    app = db.execute(
        "SELECT a.*, p.name, p.mobile, p.district, p.locality FROM applications a "
        "JOIN applicants p USING (applicant_id) WHERE a.application_id = ?",
        (application_id,)).fetchone()
    if app is None:
        return None

    events = db.execute(
        "SELECT e.*, u.display_name FROM stage_events e "
        "LEFT JOIN users u ON u.user_id = e.recorded_by_user_id "
        "WHERE e.application_id = ? ORDER BY e.occurred_at, e.event_id",
        (application_id,)).fetchall()
    current = current_stage_events(events)
    reasons = load_json(DELAY_REASONS_PATH) if DELAY_REASONS_PATH.exists() else {}

    issues = db.execute(
        "SELECT * FROM issues WHERE application_id = ? ORDER BY priority, issue_id",
        (application_id,)).fetchall()
    issues_by_document = _group([i for i in issues if i["document_id"]], "document_id")

    documents = []
    for doc in db.execute("SELECT * FROM documents WHERE application_id = ? "
                          "ORDER BY required_type, recorded_at, document_id", (application_id,)):
        found = [f"{i['issue_code']} ({i['status'].lower().replace('_', ' ')})"
                 for i in issues_by_document.get(doc["document_id"], [])]
        if doc["status"] == "REPLACED":
            result = "Replaced by a newer document" + (f". Earlier: {', '.join(found)}" if found else "")
        else:
            result = ", ".join(found) if found else "No issue found"
        documents.append({
            "required_type": doc["required_type"], "provided_type": doc["actual_type"],
            "issue_date": doc["issue_date"], "status": doc["status"],
            "recorded_at": doc["recorded_at"][:10], "validation": result,
            "has_open_issue": any(i["status"] in OPEN_STATUSES
                                  for i in issues_by_document.get(doc["document_id"], [])),
        })
    for issue in issues:  # a document that was never provided has no row of its own
        if issue["issue_code"] == "DOC_MISSING":
            documents.append({
                "required_type": issue["field"], "provided_type": None, "issue_date": None,
                "status": "NOT PROVIDED", "recorded_at": None,
                "validation": f"DOC_MISSING ({issue['status'].lower().replace('_', ' ')})",
                "has_open_issue": issue["status"] in OPEN_STATUSES,
            })

    actions = db.execute(
        _ACTION_SQL + " WHERE i.application_id = ? ORDER BY i.priority, r.action_id",
        (application_id,)).fetchall()

    return {
        "application": {
            "application_id": application_id,
            "applicant_id": app["applicant_id"],
            "applicant": mask_name(app["name"]),
            "mobile": mask_mobile(app["mobile"]),
            "district": app["district"],
            "locality": app["locality"] or NOT_RECORDED,
            "scheme_id": app["scheme_id"],
            "livelihood_sector": app["livelihood_sector"],
            "annual_household_income": app["annual_household_income"],
            "application_date": app["application_date"],
            "application_status": app["application_status"],
            "use_case": use_case_map().get(application_id, NOT_IN_DEMO_SET),
            "current_stage": current[0]["stage"] if current else "Unknown",
            "stage_entered": current[0]["occurred_at"][:10] if current else None,
            "last_updated": max((e["occurred_at"] for e in events), default="")[:10] or None,
            # Bank numbers are never shown, only whether they were recorded.
            "bank_details": "Recorded" if app["bank_reference"] and app["ifsc_reference"]
                            else ("Partly recorded" if app["bank_reference"] or app["ifsc_reference"]
                                  else NOT_RECORDED),
            "bank_account_status": app["bank_account_status"] or NOT_RECORDED,
        },
        "documents": documents,
        "events": [{
            "when": e["occurred_at"][:10], "event_type": e["event_type"], "stage": e["stage"],
            "owner": e["owner"] or NOT_RECORDED,
            "reason": (f"{e['reason_code']} – {reasons[e['reason_code']]}"
                       if e["reason_code"] in reasons else e["reason_code"] or NOT_RECORDED),
            "recorded_by": e["display_name"] or "System",
        } for e in events],
        "issues": [{
            "issue_id": i["issue_id"], "code": i["issue_code"], "title": issue_title(i["issue_code"]),
            "priority": i["priority"], "owner": i["owner"], "status": i["status"],
            "field": i["field"], "evidence": i["evidence"],
            "detected": i["detected_at"][:10],
            "resolved": i["resolved_at"][:10] if i["resolved_at"] else None,
        } for i in issues],
        "actions": [_action_row(r) for r in actions],
    }


def get_case(db: sqlite3.Connection, application_id: str, user_id: int) -> dict | None:
    """Everything the Case Details page shows for one application, scoped by role."""
    from src.citizen_service import AccessDenied
    role, allowed = _visible_applications(db, user_id)
    if role == "CASE_WORKER" and application_id not in allowed:
        raise AccessDenied("You can only view cases assigned to you.")
    return _load_case(db, application_id)


_ACTION_SQL = (
    "SELECT r.*, i.application_id, i.issue_code, i.priority, i.owner AS issue_owner, "
    "i.status AS issue_status, u.display_name AS assigned_to FROM recovery_actions r "
    "JOIN issues i USING (issue_id) LEFT JOIN users u ON u.user_id = r.assigned_to_user_id"
)
PROGRESS_CHOICES = ["All", "Not completed", "Completed"]


def list_actions(
    db: sqlite3.Connection,
    user_id: int,
    search: str = "",
    approval_status: str | None = None,
    action_type: str | None = None,
    priority: str | None = None,
    progress: str = "All",
) -> list[dict]:
    """Recovery actions visible to this staff member, most urgent first."""
    _, allowed = _visible_applications(db, user_id)
    needle = search.strip().casefold()
    rows = []
    for r in db.execute(_ACTION_SQL + " ORDER BY i.priority, i.application_id, r.action_id"):
        if allowed is not None and r["application_id"] not in allowed:
            continue
        if needle and needle not in r["application_id"].casefold():
            continue
        if approval_status and r["approval_status"] != approval_status:
            continue
        if action_type and r["action_type"] != action_type:
            continue
        if priority and r["priority"] != priority:
            continue
        if progress == "Completed" and not r["completed_at"]:
            continue
        if progress == "Not completed" and r["completed_at"]:
            continue
        rows.append(_action_row(r))
    return rows


def action_type_options(db: sqlite3.Connection, user_id: int) -> list[str]:
    _, allowed = _visible_applications(db, user_id)
    if allowed is None:
        return [r[0] for r in db.execute(
            "SELECT DISTINCT action_type FROM recovery_actions ORDER BY 1")]
    if not allowed:
        return []
    return sorted({
        r[0] for r in db.execute(
            "SELECT r.action_type, i.application_id FROM recovery_actions r "
            "JOIN issues i USING (issue_id)"
        ) if r[1] in allowed
    })


def _action_row(r) -> dict:
    return {
        "application_id": r["application_id"],
        "action_id": r["action_id"], "issue_code": r["issue_code"],
        "issue": issue_title(r["issue_code"]), "priority": r["priority"],
        "action_type": r["action_type"], "description": r["description"],
        "owner": r["issue_owner"], "assigned_to": r["assigned_to"] or "Not assigned",
        "approval_status": r["approval_status"], "issue_status": r["issue_status"],
        "progress": f"Completed {r['completed_at'][:10]}" if r["completed_at"] else "Not completed",
        "created": r["created_at"][:10],
    }


# --- B. application queue -----------------------------------------------------------


def list_queue(
    db: sqlite3.Connection,
    user_id: int,
    search: str = "",
    use_case: str | None = None,
    stage: str | None = None,
    priority: str | None = None,
    issue_status: str = "Open",
) -> list[dict]:
    """One row per visible application, most urgent first.

    The issue filters decide which issues count. An application is listed if at least
    one issue matches, and the row shows the most urgent of the matching issues.
    With issue status "All" and no priority, applications without issues are listed too.
    """
    _, allowed = _visible_applications(db, user_id)
    cases = use_case_map()
    events = _group(db.execute("SELECT * FROM stage_events").fetchall(), "application_id")
    issues = _group(db.execute("SELECT * FROM issues").fetchall(), "application_id")
    needle = search.strip().casefold()
    filter_by_issue = issue_status != "All" or priority is not None

    rows = []
    for app in db.execute("SELECT * FROM applications ORDER BY application_id"):
        app_id = app["application_id"]
        if allowed is not None and app_id not in allowed:
            continue
        label = cases.get(app_id, NOT_IN_DEMO_SET)
        history = events.get(app_id, [])
        current = current_stage_events(history)
        current_stage = current[0]["stage"] if current else None

        if needle and needle not in app_id.casefold():
            continue
        if use_case and label != use_case:
            continue
        if stage and current_stage != stage:
            continue

        matching = [i for i in issues.get(app_id, [])
                    if _status_matches(i["status"], issue_status)
                    and (priority is None or i["priority"] == priority)]
        if filter_by_issue and not matching:
            continue

        top = min(matching, key=lambda i: (i["priority"], i["issue_id"]), default=None)
        extra = len(matching) - 1
        rows.append({
            "application_id": app_id,
            "applicant": app["applicant_id"],
            "use_case": label,
            "stage": current_stage or "Unknown",
            "application_status": app["application_status"],
            "issue_code": top["issue_code"] if top else None,
            "issue": (issue_title(top["issue_code"]) + (f" (+{extra} more)" if extra else ""))
                     if top else "No issue recorded",
            "priority": top["priority"] if top else None,
            "owner": top["owner"] if top else None,
            "issue_status": top["status"] if top else None,
            "issue_count": len(matching),
            "last_updated": max((e["occurred_at"] for e in history), default="")[:10] or None,
        })
    rows.sort(key=lambda r: (r["priority"] or "Z", r["application_id"]))
    return rows


# --- A. overview --------------------------------------------------------------------


def get_overview(db: sqlite3.Connection, user_id: int) -> dict:
    _, allowed = _visible_applications(db, user_id)
    cases = use_case_map()
    issues_by_app = _group(
        db.execute("SELECT application_id, issue_code, priority, status FROM issues").fetchall(),
        "application_id",
    )
    per_case: dict[str, dict] = {}
    by_priority = {p: 0 for p in PRIORITIES}
    code_counts: dict[str, dict] = {}
    total_apps = open_issues = resolved_issues = 0
    overdue_apps: set[str] = set()

    for row in db.execute("SELECT application_id FROM applications"):
        app_id = row["application_id"]
        if allowed is not None and app_id not in allowed:
            continue
        total_apps += 1
        label = cases.get(app_id, NOT_IN_DEMO_SET)
        entry = per_case.setdefault(
            label, {"use_case": label, "applications": 0, "open_issues": 0, "resolved_issues": 0})
        entry["applications"] += 1
        for issue in issues_by_app.get(app_id, []):
            status = issue["status"]
            if status in OPEN_STATUSES:
                open_issues += 1
                entry["open_issues"] += 1
                by_priority[issue["priority"]] = by_priority.get(issue["priority"], 0) + 1
                if issue["issue_code"] == "WF_STAGE_OVERDUE":
                    overdue_apps.add(app_id)
                bucket = code_counts.setdefault(
                    issue["issue_code"],
                    {"code": issue["issue_code"], "issue": issue_title(issue["issue_code"]),
                     "priority": issue["priority"], "open_issues": 0},
                )
                if issue["priority"] < bucket["priority"]:
                    bucket["priority"] = issue["priority"]
                bucket["open_issues"] += 1
            elif status == "RESOLVED":
                resolved_issues += 1
                entry["resolved_issues"] += 1

    by_code = sorted(code_counts.values(), key=lambda r: (r["priority"], -r["open_issues"]))
    return {
        "total_applications": total_apps,
        "open_issues": open_issues,
        "resolved_issues": resolved_issues,
        "overdue_applications": len(overdue_apps),
        "by_use_case": sorted(per_case.values(), key=lambda e: e["use_case"]),
        "by_priority": by_priority,
        "by_code": by_code,
    }
