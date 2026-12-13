"""Backend for the Citizen Dashboard.

Goes in:   an open database connection and the user_id of the signed-in citizen.
Comes out: plain lists and dictionaries, or a saved application.

Access rule: every function starts from the user_id, looks up that citizen's own
applicant record in the database, and only ever reads rows linked to it. The screen
never passes an applicant_id. An application that belongs to someone else, or does not
exist, raises the same AccessDenied, so a citizen cannot probe for other records.

This file reports facts and saves what the citizen typed. It never approves, rejects or
decides eligibility. Python does all the validation. Only synthetic data is expected:
no Aadhaar number, bank account number or document file is asked for or stored.
"""

import math
import re
import sqlite3
from datetime import date, datetime

from src.dashboard_data import (
    DELAY_REASONS_PATH,
    NOT_RECORDED,
    OPEN_STATUSES,
    demo_date,
    issue_title,
)
from src.document_checks import check_documents
from src.generate_data import WRONG_TYPES
from src.issue_service import RULES, sync_issues
from src.models import LivelihoodSector
from src.monitor import current_stage_events
from src.schemes import get_scheme, list_published_schemes, load_scheme_config, scheme_name
from src.validation import MOBILE_PATTERN, load_json

# Things a citizen can be asked to fix. Delay and record problems are staff work.
CITIZEN_FIX_CODES = {
    "DOC_MISSING", "DOC_WRONG_TYPE", "DOC_EXPIRED", "DOC_NAME_MISMATCH",
    "FLD_MOBILE_INVALID", "FLD_INCOME_INVALID", "FLD_DOB_INVALID",
    "FLD_BANK_DETAILS_MISSING",
}

# What the citizen is told to do, in plain words. Kept here so staff wording stays internal.
HOW_TO_FIX = {
    "DOC_MISSING": "Provide this document.",
    "DOC_WRONG_TYPE": "Provide the correct type of document.",
    "DOC_EXPIRED": "Provide a more recent document.",
    "DOC_NAME_MISMATCH": "A case worker will compare the names. You may be asked to "
                         "provide a corrected document.",
    "FLD_MOBILE_INVALID": "Correct your mobile number (10 digits).",
    "FLD_INCOME_INVALID": "Correct your household income.",
    "FLD_DOB_INVALID": "Correct your date of birth.",
    "FLD_BANK_DETAILS_MISSING": "Provide the missing bank detail when a case worker asks "
                                "for it. Never type a real bank number into this demo.",
}

# Shown for issues that are not the citizen's to fix.
STAFF_ISSUE_TEXT = {
    "WF_STAGE_OVERDUE": "This stage has taken longer than the prototype's demo time limit. "
                        "There is nothing you need to do.",
    "WF_STALL_UNEXPLAINED": "No reason for the delay has been recorded yet. "
                            "There is nothing you need to do.",
    "WF_STAGE_UNKNOWN": "A case worker needs to check the record of your stage.",
    "WF_TIMESTAMP_CONFLICT": "A case worker needs to check the dates on your record.",
    "DUP_POSSIBLE": "A case worker will compare this with another application.",
}

PROVIDED_TYPE_CHOICES = list(RULES["required_documents"]) + WRONG_TYPES
MAX_INCOME = 100_000_000
# A long run of digits could be an Aadhaar or bank account number. Neither is accepted.
LONG_DIGITS = re.compile(r"\d(?:[\s-]?\d){8,}")


class AccessDenied(Exception):
    """The record is not linked to the signed-in citizen, or does not exist."""


class InvalidSubmission(Exception):
    """The form has mistakes. .errors lists them in plain words."""

    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


# --- who is signed in ---------------------------------------------------------------


def list_demo_logins(db: sqlite3.Connection) -> list[dict]:
    """The citizens who can be chosen in the demo sign-in. There are no passwords."""
    return [{"user_id": r["user_id"], "name": r["display_name"]} for r in db.execute(
        "SELECT user_id, display_name FROM users "
        "WHERE role = 'CITIZEN' AND applicant_id IS NOT NULL ORDER BY user_id")]


def _applicant_id(db: sqlite3.Connection, user_id: int) -> str:
    row = db.execute("SELECT applicant_id FROM users WHERE user_id = ? AND role = 'CITIZEN'",
                     (user_id,)).fetchone()
    if row is None or row["applicant_id"] is None:
        raise AccessDenied("This user is not a citizen with an applicant record.")
    return row["applicant_id"]


def _own_application(db: sqlite3.Connection, user_id: int, application_id: str):
    applicant_id = _applicant_id(db, user_id)
    row = db.execute("SELECT * FROM applications WHERE application_id = ? AND applicant_id = ?",
                     (application_id, applicant_id)).fetchone()
    if row is None:
        raise AccessDenied("That application is not one of yours.")
    return row


def get_profile(db: sqlite3.Connection, user_id: int) -> dict:
    """The citizen's own details, for prefilling the form. Own data only."""
    row = db.execute("SELECT * FROM applicants WHERE applicant_id = ?",
                     (_applicant_id(db, user_id),)).fetchone()
    return {"name": row["name"], "mobile": row["mobile"], "district": row["district"],
            "locality": row["locality"] or ""}


# --- small helpers ------------------------------------------------------------------


def stage_label(stage: str | None) -> str:
    return stage.replace("_", " ").title() if stage else "Unknown"


def _reasons() -> dict:
    return load_json(DELAY_REASONS_PATH) if DELAY_REASONS_PATH.exists() else {}


def _stage_of(db: sqlite3.Connection, application_id: str) -> tuple[str, str | None]:
    events = db.execute("SELECT * FROM stage_events WHERE application_id = ?",
                        (application_id,)).fetchall()
    current = current_stage_events(events)
    return (current[0]["stage"], current[0]["occurred_at"][:10]) if current else ("Unknown", None)


def _history(db: sqlite3.Connection, application_id: str) -> list[dict]:
    reasons = _reasons()
    rows = db.execute("SELECT * FROM stage_events WHERE application_id = ? "
                      "ORDER BY occurred_at, event_id", (application_id,))
    return [{
        "when": e["occurred_at"][:10],
        "application_id": application_id,
        "stage": stage_label(e["stage"]),
        "event": "Moved to this stage" if e["event_type"] == "STAGE_ENTERED" else "Update recorded",
        # The owner is internal. Only a recorded, approved-vocabulary reason is shown.
        "note": reasons.get(e["reason_code"], "") if e["reason_code"] else "",
    } for e in rows]


def _issue_rows(db: sqlite3.Connection, application_id: str) -> list:
    return db.execute("SELECT * FROM issues WHERE application_id = ? ORDER BY priority, issue_id",
                      (application_id,)).fetchall()


def _field_label(field: str | None) -> str:
    return field.replace("_", " ").capitalize() if field else ""


ISSUE_STATUS_TEXT = {"OPEN": "Open", "AWAITING_VERIFICATION": "Awaiting verification",
                     "RESOLVED": "Resolved", "WAIVED": "Waived"}


def _issue_view(i) -> dict:
    """One issue as a citizen may see it. Staff-only evidence is left out."""
    fixable = i["issue_code"] in CITIZEN_FIX_CODES
    return {
        "issue_id": i["issue_id"],
        "application_id": i["application_id"],
        "code": i["issue_code"],
        "title": issue_title(i["issue_code"]),
        "item": _field_label(i["field"]) if fixable else "",
        "problem": i["evidence"] if fixable else STAFF_ISSUE_TEXT.get(i["issue_code"], ""),
        "how_to_fix": HOW_TO_FIX.get(i["issue_code"], "") if fixable else "",
        "citizen_action_needed": fixable,
        "status": i["status"],
        "status_text": ISSUE_STATUS_TEXT.get(i["status"], i["status"].title()),
        "detected": i["detected_at"][:10],
        "resolved": i["resolved_at"][:10] if i["resolved_at"] else None,
    }


# --- 1. My Dashboard ----------------------------------------------------------------


def list_applications(db: sqlite3.Connection, user_id: int) -> list[dict]:
    """Only this citizen's applications, newest first."""
    applicant_id = _applicant_id(db, user_id)
    rows = []
    for app in db.execute("SELECT * FROM applications WHERE applicant_id = ? "
                          "ORDER BY application_date DESC, application_id DESC", (applicant_id,)):
        stage, entered = _stage_of(db, app["application_id"])
        open_fixes = sum(1 for i in _issue_rows(db, app["application_id"])
                         if i["status"] in OPEN_STATUSES and i["issue_code"] in CITIZEN_FIX_CODES)
        rows.append({
            "application_id": app["application_id"],
            "scheme_id": app["scheme_id"],
            "scheme_name": scheme_name(app["scheme_id"]),
            "application_date": app["application_date"],
            "application_status": app["application_status"],
            "current_stage": stage_label(stage),
            "stage_entered": entered,
            "open_fixes": open_fixes,
        })
    return rows


def get_dashboard(db: sqlite3.Connection, user_id: int) -> dict:
    applications = list_applications(db, user_id)
    updates = []
    for app in applications:
        updates += [dict(h, kind="Stage") for h in _history(db, app["application_id"])]
        for i in _issue_rows(db, app["application_id"]):
            if i["issue_code"] not in CITIZEN_FIX_CODES:
                continue
            title = issue_title(i["issue_code"])
            updates.append({"when": i["detected_at"][:10], "application_id": app["application_id"],
                            "kind": "To fix", "stage": "", "event": f"Found: {title}", "note": ""})
            if i["resolved_at"]:
                updates.append({"when": i["resolved_at"][:10],
                                "application_id": app["application_id"], "kind": "To fix",
                                "stage": "", "event": f"Fixed: {title}", "note": ""})
    updates.sort(key=lambda u: u["when"], reverse=True)
    return {
        "name": get_profile(db, user_id)["name"],
        "application_count": len(applications),
        "open_fixes": sum(a["open_fixes"] for a in applications),
        "message_count": len(list_messages(db, user_id)),
        "applications": applications,
        "latest_updates": updates[:8],
    }


# --- 2. Browse Schemes --------------------------------------------------------------
# The catalogue is public demo content, so it needs no applicant record. Everything is
# read from data/config/schemes.json; nothing about a scheme is written in page code.


def _documents(scheme) -> list[dict]:
    return [{"document_type": name, "label": rule.label,
             "demo_validity_days": rule.valid_for_days, "name_must_match": rule.name_must_match}
            for name, rule in scheme.required_documents.items()]


def list_schemes() -> list[dict]:
    """The published demo schemes, for the scheme cards. AP-CLSS is not published."""
    config = load_scheme_config()
    return [{
        "scheme_id": scheme_id, "name": s.name, "icon": s.icon, "version": s.version,
        "short_purpose": s.short_purpose, "intended_group": s.intended_group,
        "criteria": [c.summary for c in s.eligibility_criteria],
        "documents": [d["label"] for d in _documents(s)],
        "notice": config.notice,
    } for scheme_id, s in list_published_schemes(config)]


def get_scheme_details(scheme_id: str) -> dict:
    """One published scheme for the detail page. Raises schemes.UnknownScheme otherwise."""
    config = load_scheme_config()
    s = get_scheme(scheme_id, config)
    stages = config.common.stages
    return {
        "scheme_id": scheme_id, "name": s.name, "icon": s.icon, "version": s.version,
        "purpose": s.purpose, "intended_group": s.intended_group,
        "allowed_sectors": [sector.value for sector in s.allowed_sectors],
        "criteria": [{"question": c.question, "criterion": c.summary}
                     for c in s.eligibility_criteria],
        "documents": _documents(s),
        "demo_assumptions": list(s.demo_assumptions),
        "stages": [{"stage": stage_label(name), "demo_time_limit_days": rule.max_days}
                   for name, rule in stages.items()],
        "notice": config.notice,
        "approved": config.approval.status == "APPROVED",
    }


# --- 5. Track Application -----------------------------------------------------------


def track_application(db: sqlite3.Connection, user_id: int, application_id: str) -> dict:
    app = _own_application(db, user_id, application_id)
    stage, entered = _stage_of(db, application_id)
    issues = [_issue_view(i) for i in _issue_rows(db, application_id)]
    return {
        "application_id": application_id,
        "application_status": app["application_status"],
        "application_date": app["application_date"],
        "current_stage": stage_label(stage),
        "stage_entered": entered,
        "history": _history(db, application_id),
        "issues": issues,
    }


# --- 6. Fix Checklist ---------------------------------------------------------------


def get_fix_checklist(db: sqlite3.Connection, user_id: int, application_id: str) -> dict:
    _own_application(db, user_id, application_id)
    items = [_issue_view(i) for i in _issue_rows(db, application_id)
             if i["issue_code"] in CITIZEN_FIX_CODES]
    return {
        "application_id": application_id,
        "to_fix": [i for i in items if i["status"] in OPEN_STATUSES],
        "fixed": [i for i in items if i["status"] == "RESOLVED"],
    }


# --- 7. My Messages -----------------------------------------------------------------


def list_messages(db: sqlite3.Connection, user_id: int) -> list[dict]:
    """Only wording that a person approved. Drafts and pending text are never returned."""
    applicant_id = _applicant_id(db, user_id)
    rows = db.execute(
        "SELECT r.action_id, r.approved_message, r.reviewed_at, i.application_id, i.issue_code "
        "FROM recovery_actions r JOIN issues i USING (issue_id) "
        "JOIN applications a ON a.application_id = i.application_id "
        "WHERE a.applicant_id = ? AND r.approval_status = 'APPROVED' "
        "AND r.approved_message IS NOT NULL AND TRIM(r.approved_message) <> '' "
        "ORDER BY r.reviewed_at DESC, r.action_id DESC", (applicant_id,))
    return [{
        "message_id": r["action_id"],
        "application_id": r["application_id"],
        "about": issue_title(r["issue_code"]),
        "message": r["approved_message"],
        "approved_on": (r["reviewed_at"] or "")[:10] or NOT_RECORDED,
    } for r in rows]


# --- 3. New Application -------------------------------------------------------------


def _clean(value) -> str:
    return " ".join(str(value or "").split())


def _text_errors(label: str, value: str, errors: list[str], required: bool = True) -> None:
    if required and not value:
        errors.append(f"{label} is required.")
    elif len(value) > 80:
        errors.append(f"{label} is too long (80 characters at most).")
    elif LONG_DIGITS.search(value):
        errors.append(f"{label} must not contain long numbers. Do not type an Aadhaar, "
                      "bank account or other real ID number.")


def validate_submission(form: dict, today: date) -> list[str]:
    """Return every mistake in the form. An empty list means it can be saved."""
    errors: list[str] = []

    mobile = _clean(form.get("mobile"))
    if not MOBILE_PATTERN.fullmatch(mobile):
        errors.append("Mobile number must be 10 digits and start with 6, 7, 8 or 9.")
    _text_errors("District", _clean(form.get("district")), errors)
    _text_errors("Locality", _clean(form.get("locality")), errors, required=False)

    if form.get("livelihood_sector") not in {s.value for s in LivelihoodSector}:
        errors.append("Choose a livelihood sector from the list.")

    income = form.get("annual_household_income")
    if (isinstance(income, bool) or not isinstance(income, (int, float))
            or not math.isfinite(income) or income < 0 or income > MAX_INCOME):
        errors.append(f"Annual household income must be a number from 0 to {MAX_INCOME:,}.")

    seen = set()
    for doc in form.get("documents", []):
        required_type = doc.get("required_type")
        label = str(required_type)
        if required_type not in RULES["required_documents"] or required_type in seen:
            errors.append(f"{label} is not a document this scheme asks for.")
            continue
        seen.add(required_type)
        if not doc.get("provided"):
            continue
        if doc.get("actual_type") not in PROVIDED_TYPE_CHOICES:
            errors.append(f"{label}: choose the type of document from the list.")
        _text_errors(f"{label}: name on document", _clean(doc.get("name_on_document")), errors)
        issued = doc.get("issue_date")
        if not isinstance(issued, date) or isinstance(issued, datetime):
            errors.append(f"{label}: enter the issue date.")
        elif issued > today:
            errors.append(f"{label}: the issue date cannot be in the future.")
        elif issued.year < 1950:
            errors.append(f"{label}: the issue date is too old to be right.")
    return errors


def _next_application_id(db: sqlite3.Connection) -> str:
    numbers = [int(r[0][3:]) for r in db.execute(
        "SELECT application_id FROM applications WHERE application_id GLOB 'APP[0-9]*'")]
    return f"APP{max(numbers, default=0) + 1:03d}"


def submit_application(db: sqlite3.Connection, user_id: int, form: dict) -> str:
    """Validate, then save the application, its first stage and document details together.

    The applicant's name and date of birth come from their own record, not the form.
    Contact details typed in the form update that record. The same checks that staff
    see are then run, so anything missing shows up on the Fix Checklist.
    """
    applicant_id = _applicant_id(db, user_id)
    today = date.fromisoformat(demo_date())
    errors = validate_submission(form, today)
    if errors:
        raise InvalidSubmission(errors)

    applicant = db.execute("SELECT * FROM applicants WHERE applicant_id = ?",
                           (applicant_id,)).fetchone()
    contact = (_clean(form["mobile"]), _clean(form["district"]), _clean(form.get("locality")) or None)
    stamp = f"{today.isoformat()}T{datetime.now():%H:%M:%S}"

    with db:  # one transaction: everything is saved, or nothing is
        application_id = _next_application_id(db)
        if contact != (applicant["mobile"], applicant["district"], applicant["locality"]):
            db.execute("UPDATE applicants SET mobile = ?, district = ?, locality = ? "
                       "WHERE applicant_id = ?", (*contact, applicant_id))
        db.execute(
            "INSERT INTO applications (application_id, applicant_id, scheme_id, "
            "livelihood_sector, annual_household_income, application_date, application_status) "
            "VALUES (?, ?, ?, ?, ?, ?, 'SUBMITTED')",
            (application_id, applicant_id, RULES["scheme_id"], form["livelihood_sector"],
             float(form["annual_household_income"]), today.isoformat()))
        db.execute(
            "INSERT INTO stage_events (application_id, recorded_by_user_id, event_type, stage, "
            "occurred_at) VALUES (?, ?, 'STAGE_ENTERED', 'SUBMITTED', ?)",
            (application_id, user_id, stamp))
        for doc in form.get("documents", []):
            if doc.get("provided"):
                db.execute(
                    "INSERT INTO documents (application_id, required_type, actual_type, "
                    "name_on_document, issue_date, status, recorded_at) "
                    "VALUES (?, ?, ?, ?, ?, 'RECEIVED', ?)",
                    (application_id, doc["required_type"], doc["actual_type"],
                     _clean(doc["name_on_document"]), doc["issue_date"].isoformat(), stamp))
        db.execute(
            "INSERT INTO audit_log (user_id, application_id, event_type, details, created_at) "
            "VALUES (?, ?, 'CITIZEN_APPLICATION_SUBMITTED', ?, ?)",
            (user_id, application_id, "Application submitted from the Citizen Dashboard.", stamp))
        # Contact details can change what is reported on the citizen's earlier applications.
        for row in db.execute("SELECT application_id FROM applications WHERE applicant_id = ?",
                              (applicant_id,)).fetchall():
            sync_issues(db, row["application_id"], today)
    return application_id


def preview_checks(form: dict, applicant_name: str) -> list[str]:
    """What the document checks would report for the form as typed. Nothing is saved."""
    today = date.fromisoformat(demo_date())
    if validate_submission(form, today):
        return []
    documents = [{"document_id": n, "required_type": d["required_type"],
                  "actual_type": d["actual_type"], "name_on_document": _clean(d["name_on_document"]),
                  "issue_date": d["issue_date"].isoformat(), "recorded_at": today.isoformat()}
                 for n, d in enumerate(form["documents"]) if d.get("provided")]
    return [f"{issue_title(f.code)}: {_field_label(f.field)}"
            for f, _ in check_documents(applicant_name, documents, RULES, today)]
