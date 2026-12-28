"""Loads the synthetic dataset into SQLite, runs the checks and verifies the result.

    python -m src.seed            add anything that is missing (safe to repeat)
    python -m src.seed --reset    back up data/app.db, then build it again
                                  (refused if citizens have registered; their accounts
                                  would be lost)

The dataset is read from data/synthetic/. No AI calls are made or recorded.
"""

import argparse
import sqlite3
from collections import Counter
from datetime import date, datetime
from pathlib import Path

from src import app_mode, auth, database, migrations
from src.database import DATABASE_PATH, connect, create_tables
from src.generate_data import DEMO_SETTINGS_PATH, SYNTHETIC_DIR
from src.issue_service import detect, sync_issues
from src.validation import load_json

DEMO_DATE = date.fromisoformat(load_json(DEMO_SETTINGS_PATH)["demo_date"])


def read_dataset() -> dict[str, list[dict]]:
    names = ["users", "applicants", "applications", "documents", "stage_events", "cases"]
    return {name: load_json(SYNTHETIC_DIR / f"{name}.json") for name in names}


def _insert(connection, table: str, row: dict) -> None:
    columns = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    connection.execute(f"INSERT INTO {table} ({columns}) VALUES ({marks})", list(row.values()))


def seed(connection: sqlite3.Connection) -> int:
    """Add the applications that are not there yet. Returns how many were added.

    Everything is saved together: if one row fails, nothing is saved.
    """
    auth.check_demo_database(connection)  # demo mode never seeds a production database
    if app_mode.is_demo():
        database.mark_as_demo(connection)  # a database built in demo mode is a demo database
    migrations.apply_pending(connection)  # additive tables only. Never changes old rows.
    data = read_dataset()
    have = {r[0] for r in connection.execute("SELECT application_id FROM applications")}
    new_cases = [c for c in data["cases"] if c["application_id"] not in have]
    new_ids = {c["application_id"] for c in new_cases}
    applicant_ids = {a["applicant_id"] for a in data["applications"]
                     if a["application_id"] in new_ids}

    with connection:
        for row in data["applicants"]:
            if row["applicant_id"] in applicant_ids:
                _insert(connection, "applicants", row)
        for row in data["users"]:
            found = connection.execute(
                "SELECT 1 FROM users WHERE user_id = ?", (row["user_id"],)).fetchone()
            if not found:
                _insert(connection, "users", row)
        for table in ("applications", "documents", "stage_events"):
            for row in data[table]:
                if row["application_id"] in new_ids:
                    _insert(connection, table, row)

        for case in new_cases:
            application_id, worker = case["application_id"], case["case_worker_id"]
            # For fixed cases, check once before the fix so there is something to resolve.
            if case["earlier_check_date"]:
                earlier = date.fromisoformat(case["earlier_check_date"])
                sync_issues(connection, application_id, earlier, worker)
            # The sample history already contains the case worker's check of each fix.
            sync_issues(connection, application_id, DEMO_DATE, worker,
                        assume_verified=bool(case["earlier_check_date"]))
            if case["earlier_check_date"]:
                # In the sample history, a case worker approved the actions that were done.
                reviewed_at = datetime(earlier.year, earlier.month, earlier.day, 19).isoformat()
                connection.execute(
                    "UPDATE recovery_actions SET approval_status = 'APPROVED', "
                    "reviewed_by_user_id = ?, reviewed_at = ? "
                    "WHERE completed_at IS NOT NULL AND issue_id IN "
                    "(SELECT issue_id FROM issues WHERE application_id = ?)",
                    (worker, reviewed_at, application_id))

    auth.ensure_demo_accounts(connection)  # demo mode only: adds missing demo logins
    return len(new_cases)


def verify(connection: sqlite3.Connection) -> dict[str, bool]:
    """Compare the database with what the dataset was designed to show."""
    cases = read_dataset()["cases"]
    ids = {c["application_id"] for c in cases}

    def scalar(sql: str) -> int:
        return connection.execute(sql).fetchone()[0]

    def codes(application_id: str, status: str) -> list[str]:
        return sorted(r[0] for r in connection.execute(
            "SELECT issue_code FROM issues WHERE application_id = ? AND status = ?",
            (application_id, status)))

    saved = {r[0] for r in connection.execute("SELECT application_id FROM applications")}

    def open_in(use_case: int) -> list[list[str]]:
        """Saved open issue codes of each application that should still have some."""
        return [codes(c["application_id"], "OPEN") for c in cases
                if c["use_case"] == use_case and c["expected_open"]]

    delayed = "('WF_STAGE_OVERDUE', 'WF_STALL_UNEXPLAINED')"
    return {
        "75 unique applications": len(ids) == 75 and ids <= saved,
        "15 applications in each use case":
            Counter(c["use_case"] for c in cases) == {n: 15 for n in range(1, 6)},
        "all foreign keys exist":
            connection.execute("PRAGMA foreign_key_check").fetchall() == [],
        "every application has a stage event": scalar(
            "SELECT COUNT(*) FROM applications a WHERE NOT EXISTS (SELECT 1 FROM "
            "stage_events s WHERE s.application_id = a.application_id)") == 0,
        "issue documents and events belong to the same application": scalar(
            "SELECT COUNT(*) FROM issues i "
            "LEFT JOIN documents d USING (document_id) "
            "LEFT JOIN stage_events s USING (event_id) "
            "WHERE d.application_id <> i.application_id "
            "OR s.application_id <> i.application_id") == 0,
        "checks find exactly the designed open issues": all(
            sorted(p["issue_code"] for p in detect(connection, c["application_id"], DEMO_DATE))
            == c["expected_open"] for c in cases),
        "saved open and resolved issues match the design": all(
            codes(c["application_id"], "OPEN") == c["expected_open"]
            and codes(c["application_id"], "RESOLVED") == c["expected_resolved"]
            for c in cases),
        "every use case 5 application has 2+ open issues":
            len(open_in(5)) == 15 and all(len(found) >= 2 for found in open_in(5)),
        "open bank delays are reported as overdue only":
            open_in(3) == [["WF_STAGE_OVERDUE"]] * 12,
        "open unexplained delays have both issues":
            open_in(4) == [["WF_STAGE_OVERDUE", "WF_STALL_UNEXPLAINED"]] * 12,
        "each delayed application has exactly one delay action": scalar(
            "SELECT COUNT(*) FROM (SELECT i.application_id, COUNT(r.action_id) AS actions "
            "FROM issues i LEFT JOIN recovery_actions r USING (issue_id) "
            f"WHERE i.status = 'OPEN' AND i.issue_code IN {delayed} "
            "GROUP BY i.application_id) WHERE actions <> 1") == 0,
        "no AI calls recorded": scalar("SELECT COUNT(*) FROM llm_calls") == 0,
    }


def report(connection: sqlite3.Connection) -> None:
    print("\nRows in the database")
    for table in ("applicants", "users", "applications", "documents", "stage_events",
                  "issues", "recovery_actions", "llm_calls", "audit_log"):
        count = connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        print(f"  {table:18}{count:5}")

    cases = {c["application_id"]: c for c in read_dataset()["cases"]}
    issues = [r for r in connection.execute("SELECT * FROM issues")
              if r["application_id"] in cases]

    print("\nIssues by use case (P1-P4 count open issues only)")
    print(f"  {'Use case':40}{'Apps':>5}{'Open':>6}{'Fixed':>6}"
          f"{'P1':>5}{'P2':>5}{'P3':>5}{'P4':>5}")
    for number in range(1, 6):
        group = [c for c in cases.values() if c["use_case"] == number]
        rows = [i for i in issues if cases[i["application_id"]]["use_case"] == number]
        open_rows = [i for i in rows if i["status"] == "OPEN"]
        priority = Counter(i["priority"] for i in open_rows)
        print(f"  {number}. {group[0]['use_case_name']:37}{len(group):5}{len(open_rows):6}"
              f"{len(rows) - len(open_rows):6}"
              + "".join(f"{priority[p]:5}" for p in ("P1", "P2", "P3", "P4")))

    print("\nIssues by code (open + resolved)")
    for code, count in sorted(Counter(i["issue_code"] for i in issues).items()):
        print(f"  {code:28}{count:4}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reset", action="store_true", help="back up and rebuild")
    parser.add_argument("--database", type=Path, default=DATABASE_PATH)
    options = parser.parse_args()
    path = options.database

    # Stage history cannot be deleted row by row, so a reset starts a new file.
    if options.reset and path.exists():
        existing = connect(path)
        try:
            registered = existing.execute(
                "SELECT COUNT(*) FROM user_credentials WHERE is_demo = 0").fetchone()[0]
        except sqlite3.Error:
            registered = 0  # tables not created yet, so nobody can have registered
        finally:
            existing.close()
        if registered:
            raise SystemExit(f"Refusing to reset: {registered} citizen registration(s) exist and "
                             "would be moved out of the database. Nothing was changed.")
        backup = path.with_name(f"{path.stem}.backup.db")
        path.replace(backup)
        print(f"Old database moved to {backup.name} (replacing any earlier backup)")

    path.parent.mkdir(parents=True, exist_ok=True)  # data/demo/ in demo mode
    connection = connect(path)
    create_tables(connection)
    try:
        auth.check_demo_database(connection)
    except auth.NotADemoDatabase as problem:
        connection.close()
        raise SystemExit(f"{problem} Nothing was changed.")
    has_data = connection.execute("SELECT COUNT(*) FROM applications").fetchone()[0] > 0
    if has_data and migrations.pending(connection):
        connection.close()
        raise SystemExit("This database has data and needs new tables first. Run "
                         "`python -m src.migrate --apply` (it makes a backup and compares "
                         "every row before and after).")
    print(f"Applications added: {seed(connection)}")
    report(connection)

    results = verify(connection)
    connection.close()
    print("\nChecks")
    for name, passed in results.items():
        print(f"  {'PASS' if passed else 'FAIL'}  {name}")
    if not all(results.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
