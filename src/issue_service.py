"""Runs every check on a saved application and keeps its issue records up to date.

Goes in:   a database connection, an application ID and the date to check against.
Comes out: new rows in issues and recovery_actions. Running it twice adds nothing.

Issue lifecycle (Python detects, a person verifies):
  OPEN                   Python found the problem.
  AWAITING_VERIFICATION  Python no longer finds it (for example a new document was recorded),
                         but a case worker has not checked the fix yet.
  RESOLVED / WAIVED      Only a case worker sets these (src/case_service.verify_issue), with a
                         reason. The one exception is a delay issue (SYSTEM_RESOLVED_CODES): it
                         clears by itself when the application leaves the late stage, which is a
                         recorded stage event, not a judgement.

An unexplained delay has two issues (late, and no recorded reason) but only one
recovery action, because both are the same delay.

Priority, owner and next action come from data/config/issue_catalog.json.
Each application is checked against the rules of its own scheme (src/schemes.py).
"""

import sqlite3
from datetime import date

from src.document_checks import check_documents
from src.models import Application
from src.monitor import check_delay, current_stage_events
from src.schemes import LEGACY_SCHEME_ID, get_scheme_rules
from src.validation import ISSUE_CATALOG_PATH, load_json, validate_application

# The legacy AP-CLSS rules, kept for the existing New Application form and older callers.
RULES = get_scheme_rules(LEGACY_SCHEME_ID)
CATALOG = load_json(ISSUE_CATALOG_PATH)

# Delay issues end when the stage changes; nobody needs to verify that.
SYSTEM_RESOLVED_CODES = frozenset({"WF_STAGE_OVERDUE", "WF_STALL_UNEXPLAINED"})

ACTION_TYPES = {
    "DOC_MISSING": "REQUEST_DOCUMENT",
    "DOC_WRONG_TYPE": "REQUEST_DOCUMENT",
    "DOC_EXPIRED": "REQUEST_DOCUMENT",
    "DOC_NAME_MISMATCH": "REVIEW_NAME",
    "FLD_MOBILE_INVALID": "REQUEST_CORRECTION",
    "FLD_INCOME_INVALID": "REQUEST_CORRECTION",
    "FLD_DOB_INVALID": "REQUEST_CORRECTION",
    "FLD_BANK_DETAILS_MISSING": "REQUEST_CORRECTION",
    "WF_STAGE_UNKNOWN": "CORRECT_RECORD",
    "WF_TIMESTAMP_CONFLICT": "CORRECT_RECORD",
    "WF_STAGE_OVERDUE": "SEND_FOLLOW_UP",
    "WF_STALL_UNEXPLAINED": "INVESTIGATE",
}


def detect(connection: sqlite3.Connection, application_id: str, as_of: date) -> list[dict]:
    """Return the problems visible on that date. Nothing is saved."""
    end_of_day = f"{as_of.isoformat()}T23:59:59"
    row = connection.execute(
        "SELECT * FROM applications JOIN applicants USING (applicant_id) "
        "WHERE application_id = ?", (application_id,)).fetchone()
    documents = connection.execute(
        "SELECT * FROM documents WHERE application_id = ? AND recorded_at <= ?",
        (application_id, end_of_day)).fetchall()
    events = connection.execute(
        "SELECT * FROM stage_events WHERE application_id = ? AND occurred_at <= ?",
        (application_id, end_of_day)).fetchall()

    current = current_stage_events(events)
    if row is None or not current:
        raise ValueError(f"{application_id} has no application or stage event on {as_of}")

    values = {name: row[name] for name in row.keys() if name in Application.model_fields}
    values["current_stage"] = current[0]["stage"]
    values["last_stage_update_date"] = current[-1]["occurred_at"][:10]
    application = Application(**values)
    rules = get_scheme_rules(row["scheme_id"])

    problems = []

    def add(finding, document_id=None, event_id=None, recorded_owner=None):
        owner = CATALOG[finding.code]["owner"]
        if owner == "FROM_RECORD":
            owner = recorded_owner or "UNKNOWN"
        problems.append({
            "issue_code": finding.code, "field": finding.field,
            "evidence": finding.evidence, "document_id": document_id,
            "event_id": event_id, "priority": CATALOG[finding.code]["priority"],
            "owner": owner,
        })

    for finding in validate_application(application, rules):
        add(finding)
    for finding, document_id in check_documents(application.name, documents, rules, as_of):
        add(finding, document_id=document_id)
    for finding, event_id, owner in check_delay(events, rules, as_of):
        add(finding, event_id=event_id, recorded_owner=owner)
    return problems


def _key(issue) -> tuple:
    return (issue["issue_code"], issue["field"], issue["document_id"], issue["event_id"])


def sync_issues(
    connection: sqlite3.Connection,
    application_id: str,
    as_of: date,
    case_worker_id: int | None = None,
    assume_verified: bool = False,
) -> None:
    """Save new problems and move the ones that have gone. The caller commits.

    A problem that has gone becomes AWAITING_VERIFICATION, so a case worker must confirm it.
    assume_verified=True is only for loading the synthetic history (src/seed.py), whose
    earlier fixes are recorded as already checked by the case worker of that sample case.
    """
    now = f"{as_of.isoformat()}T18:00:00"
    found = {_key(p): p for p in detect(connection, application_id, as_of)}
    open_rows = connection.execute(
        "SELECT * FROM issues WHERE application_id = ? "
        "AND status IN ('OPEN', 'AWAITING_VERIFICATION')", (application_id,)).fetchall()
    existing = {_key(r): r for r in open_rows}

    for key, issue in existing.items():
        if key in found:
            continue
        if assume_verified or issue["issue_code"] in SYSTEM_RESOLVED_CODES:
            connection.execute(
                "UPDATE issues SET status = 'RESOLVED', resolved_at = ? WHERE issue_id = ?",
                (now, issue["issue_id"]))
            connection.execute(
                "UPDATE recovery_actions SET completed_at = ? "
                "WHERE issue_id = ? AND completed_at IS NULL", (now, issue["issue_id"]))
        elif issue["status"] == "OPEN":
            connection.execute(
                "UPDATE issues SET status = 'AWAITING_VERIFICATION' WHERE issue_id = ?",
                (issue["issue_id"],))
            connection.execute(
                "INSERT INTO audit_log (user_id, application_id, event_type, details, created_at) "
                "VALUES (NULL, ?, 'ISSUE_AWAITING_VERIFICATION', ?, ?)",
                (application_id, f"Issue {issue['issue_id']} ({issue['issue_code']}) is no longer "
                 "found by the Python checks. A case worker must verify the fix.", now))

    for key, problem in found.items():
        if key in existing:
            # Days overdue, and a newly recorded owner or reason, must stay current.
            connection.execute(
                "UPDATE issues SET evidence = ?, owner = ? WHERE issue_id = ?",
                (problem["evidence"], problem["owner"], existing[key]["issue_id"]))
            continue
        connection.execute(
            "INSERT INTO issues (application_id, document_id, event_id, issue_code, field, "
            "evidence, priority, owner, status, detected_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'OPEN', ?)",
            (application_id, problem["document_id"], problem["event_id"],
             problem["issue_code"], problem["field"], problem["evidence"],
             problem["priority"], problem["owner"], now))

    _add_missing_actions(connection, application_id, now, case_worker_id)


def _add_missing_actions(connection, application_id, now, case_worker_id) -> None:
    """Give every open issue one recovery action, and each delay only one in total."""
    open_issues = connection.execute(
        "SELECT * FROM issues WHERE application_id = ? "
        "AND status IN ('OPEN', 'AWAITING_VERIFICATION') ORDER BY issue_id",
        (application_id,)).fetchall()
    unexplained = {i["event_id"] for i in open_issues
                   if i["issue_code"] == "WF_STALL_UNEXPLAINED"}

    for issue in open_issues:
        code = issue["issue_code"]
        # The investigation action of the unexplained issue also covers the lateness.
        if code == "WF_STAGE_OVERDUE" and issue["event_id"] in unexplained:
            continue
        if connection.execute("SELECT 1 FROM recovery_actions WHERE issue_id = ?",
                              (issue["issue_id"],)).fetchone():
            continue

        action_type = ACTION_TYPES[code]
        description = CATALOG[code]["next_action"]
        owner = issue["owner"]
        if code == "WF_STAGE_OVERDUE" and owner == "UNKNOWN":
            action_type = "INVESTIGATE"
        if code == "WF_STALL_UNEXPLAINED":
            # This issue's owner stays UNKNOWN. A recorded stage owner is on the overdue one.
            holder = next((i["owner"] for i in open_issues
                           if i["issue_code"] == "WF_STAGE_OVERDUE"
                           and i["event_id"] == issue["event_id"]), "UNKNOWN")
            if holder != "UNKNOWN":
                description += f" Recorded stage owner: {holder}."

        # Only work that belongs to a case worker is assigned to one.
        for_case_worker = action_type == "INVESTIGATE" or owner == "CASE_WORKER"
        connection.execute(
            "INSERT INTO recovery_actions (issue_id, assigned_to_user_id, action_type, "
            "description, approval_status, created_at) VALUES (?, ?, ?, ?, 'PENDING', ?)",
            (issue["issue_id"], case_worker_id if for_case_worker else None, action_type,
             description, now))
