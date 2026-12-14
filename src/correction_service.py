"""Citizen correction replies and the case worker's verification of them.

Flow: a case worker verifies a correction message -> the citizen uploads a replacement document
for one of their own submitted documents -> the case worker records ACCEPTED or NOT_ACCEPTED.

Python decides who may do what. Nothing here uses AI. The case worker may run the normal document
analysis on the new file before deciding; that stays a suggestion until they decide.
"""

import hashlib
import re
import secrets
import sqlite3
from datetime import datetime
from pathlib import Path

from src import case_service, upload_service as up
from src.case_service import InvalidInput
from src.citizen_service import AccessDenied

OUTCOMES = ("ACCEPTED", "NOT_ACCEPTED")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _document_for_type(db, application_id: str, required_type: str) -> int | None:
    row = db.execute(
        "SELECT document_id FROM documents WHERE application_id = ? AND required_type = ? "
        "ORDER BY recorded_at DESC, document_id DESC LIMIT 1", (application_id, required_type)).fetchone()
    return row["document_id"] if row else None


def _linked_issues(db, application_id: str, required_type: str, document_id: int | None,
                   statuses: tuple[str, ...]) -> list:
    """The open issue(s) a correction is about: by document first, then by its field."""
    marks = ",".join("?" for _ in statuses)
    if document_id is not None:
        rows = db.execute(
            "SELECT * FROM issues WHERE application_id = ? AND document_id = ? "
            f"AND status IN ({marks}) ORDER BY issue_id", (application_id, document_id, *statuses)).fetchall()
        if rows:
            return rows
    return db.execute(
        "SELECT * FROM issues WHERE application_id = ? AND field = ? "
        f"AND status IN ({marks}) ORDER BY issue_id", (application_id, required_type, *statuses)).fetchall()


def _move_linked_issues(db, user_id: int, application_id: str, required_type: str, document_id: int | None,
                        statuses: tuple[str, ...], new_status: str, event_type: str, now: str) -> None:
    for issue in _linked_issues(db, application_id, required_type, document_id, statuses):
        if new_status == "RESOLVED":
            db.execute("UPDATE issues SET status = 'RESOLVED', resolved_at = ? WHERE issue_id = ?",
                       (now, issue["issue_id"]))
            db.execute("UPDATE recovery_actions SET completed_at = ? WHERE issue_id = ? AND completed_at IS NULL",
                       (now, issue["issue_id"]))
        else:
            db.execute("UPDATE issues SET status = ?, resolved_at = NULL WHERE issue_id = ?",
                       (new_status, issue["issue_id"]))
        db.execute("INSERT INTO audit_log (user_id, application_id, event_type, details, created_at) VALUES "
                   "(?, ?, ?, ?, ?)",
                   (user_id, application_id, event_type,
                    f"Issue {issue['issue_id']} ({issue['issue_code']}) moved from {issue['status']} to {new_status}.",
                    now))


def _own_verified_correction(db, user_id: int, correction_id: int):
    row = db.execute("SELECT c.*, a.applicant_id, a.application_status FROM correction_requests c "
                     "JOIN applications a USING (application_id) WHERE c.correction_id = ?",
                     (correction_id,)).fetchone()
    mine = db.execute("SELECT 1 FROM users WHERE user_id = ? AND role = 'CITIZEN' AND applicant_id = ?",
                      (user_id, row["applicant_id"] if row else "")).fetchone()
    if row is None or mine is None:
        raise AccessDenied("That message is not about one of your applications.")
    if row["status"] != "VERIFIED":
        raise AccessDenied("That message is not open for a reply.")
    return row


def replaceable_types(db, user_id: int, correction_id: int) -> list[str]:
    row = _own_verified_correction(db, user_id, correction_id)
    return [r[0] for r in db.execute(
        "SELECT DISTINCT required_type FROM uploaded_files WHERE application_id = ? AND owner_user_id = ? "
        "AND status = 'UPLOADED' ORDER BY required_type", (row["application_id"], user_id))]


def suggested_type(db, user_id: int, correction_id: int) -> str | None:
    """The document a case worker most recently asked to replace (or rejected) on this application,
    so the reply form can start on it. Only a suggestion: the citizen can still pick another."""
    row = _own_verified_correction(db, user_id, correction_id)
    flagged = db.execute(
        "SELECT required_type FROM document_reviews WHERE application_id = ? AND owner_user_id = ? "
        "AND status IN ('REPLACEMENT_REQUESTED', 'REJECTED') ORDER BY decided_at DESC, review_id DESC LIMIT 1",
        (row["application_id"], user_id)).fetchone()
    return flagged[0] if flagged and flagged[0] in replaceable_types(db, user_id, correction_id) else None


def submit_reply(db: sqlite3.Connection, user_id: int, correction_id: int, required_type: str,
                 filename: str, data: bytes, note: str = "") -> int:
    """Citizen: upload a replacement for one submitted document, in answer to a verified message."""
    row = _own_verified_correction(db, user_id, correction_id)
    if required_type not in replaceable_types(db, user_id, correction_id):
        raise InvalidInput("Choose one of the documents you submitted.")
    if db.execute("SELECT 1 FROM correction_responses WHERE correction_id = ? AND status = 'SUBMITTED'",
                  (correction_id,)).fetchone():
        raise InvalidInput("You already sent a reply. A case worker is checking it.")
    info = up.check_file(filename, data)  # same safety checks as any upload
    citizen_id = up._citizen_id(db, user_id)
    stored = f"{secrets.token_hex(16)}{info['extension']}"
    path = up._safe_path(citizen_id, stored)
    path.parent.mkdir(parents=True, exist_ok=True)
    label = re.sub(r"[^A-Za-z0-9._ \-]", "_", Path(filename).name)[:80] or "document"
    now = _now()
    path.write_bytes(data)
    try:
        with db:
            file_id = db.execute(
                "INSERT INTO uploaded_files (owner_user_id, application_id, required_type, original_name, stored_name, "
                "mime_type, size_bytes, sha256, status, uploaded_at) VALUES (?,?,?,?,?,?,?,?,'UPLOADED',?)",
                (user_id, row["application_id"], required_type, label, stored, info["mime"], len(data),
                 hashlib.sha256(data).hexdigest(), now)).lastrowid
            rid = db.execute(
                "INSERT INTO correction_responses (correction_id, application_id, file_id, citizen_note, submitted_at) "
                "VALUES (?,?,?,?,?)", (correction_id, row["application_id"], file_id, " ".join(note.split())[:500] or None, now)).lastrowid
            _move_linked_issues(db, user_id, row["application_id"], required_type,
                                _document_for_type(db, row["application_id"], required_type),
                                ("OPEN",), "AWAITING_VERIFICATION", "ISSUE_AWAITING_VERIFICATION", now)
            db.execute("INSERT INTO audit_log (user_id, application_id, event_type, details, created_at) VALUES "
                       "(?, ?, 'CORRECTION_REPLY_SUBMITTED', ?, ?)",
                       (user_id, row["application_id"], f"Citizen replied to message {correction_id} with a new {required_type}.", now))
    except sqlite3.Error:
        path.unlink(missing_ok=True)
        raise
    return rid


def citizen_replies(db, user_id: int, application_id: str) -> list[dict]:
    """The citizen's own replies and the recorded outcome (never staff-internal text beyond the outcome note)."""
    rows = db.execute(
        "SELECT r.*, f.original_name, f.required_type FROM correction_responses r JOIN uploaded_files f USING (file_id) "
        "JOIN applications a ON a.application_id = r.application_id JOIN users u ON u.applicant_id = a.applicant_id "
        "WHERE r.application_id = ? AND u.user_id = ? AND u.role = 'CITIZEN' ORDER BY r.response_id DESC", (application_id, user_id)).fetchall()
    return [dict(r) for r in rows]


def responses(db, user_id: int, application_id: str) -> list[dict]:
    """Staff view of replies for one application."""
    case_service._staff_read_check(db, user_id, application_id)
    return [dict(r) for r in db.execute(
        "SELECT r.*, f.original_name, f.required_type FROM correction_responses r JOIN uploaded_files f USING (file_id) "
        "WHERE r.application_id = ? ORDER BY r.response_id DESC", (application_id,))]


def record_outcome(db, user_id: int, response_id: int, outcome: str, note: str) -> None:
    """Case worker: record whether the new document fixed the problem. A reason is required."""
    row = db.execute("SELECT * FROM correction_responses WHERE response_id = ?", (response_id,)).fetchone()
    if row is None:
        raise AccessDenied("No such reply.")
    case_service.require_assigned(db, user_id, row["application_id"])
    if outcome not in OUTCOMES:
        raise InvalidInput("Outcome must be accepted or not accepted.")
    if row["status"] != "SUBMITTED":
        raise InvalidInput("An outcome has already been recorded for this reply.")
    text = case_service._text(note, "The outcome note", 1000)
    now = _now()
    required_type = db.execute("SELECT required_type FROM uploaded_files WHERE file_id = ?",
                               (row["file_id"],)).fetchone()["required_type"]
    document_id = _document_for_type(db, row["application_id"], required_type)
    with db:
        db.execute("UPDATE correction_responses SET status = ?, verified_by_user_id = ?, outcome_note = ?, verified_at = ? "
                   "WHERE response_id = ?", (outcome, user_id, text, now, response_id))
        if outcome == "ACCEPTED":  # the new file becomes current; the old one is kept, marked REPLACED
            db.execute("UPDATE uploaded_files SET status = 'REPLACED' WHERE application_id = ? AND required_type = "
                       "(SELECT required_type FROM uploaded_files WHERE file_id = ?) AND status = 'UPLOADED' AND file_id <> ?",
                       (row["application_id"], row["file_id"], row["file_id"]))
            if document_id is not None:
                db.execute("UPDATE documents SET status = 'REPLACED' WHERE document_id = ?", (document_id,))
            _move_linked_issues(db, user_id, row["application_id"], required_type, document_id,
                                ("OPEN", "AWAITING_VERIFICATION"), "RESOLVED", "ISSUE_RESOLVED", now)
            from src import document_verification
            document_verification.supersede(db, row["application_id"], required_type, row["file_id"], user_id, text, now)
        else:
            _move_linked_issues(db, user_id, row["application_id"], required_type, document_id,
                                ("AWAITING_VERIFICATION",), "OPEN", "ISSUE_REOPENED", now)
        db.execute("INSERT INTO audit_log (user_id, application_id, event_type, details, created_at) VALUES "
                   "(?, ?, 'CORRECTION_REPLY_VERIFIED', ?, ?)",
                   (user_id, row["application_id"], f"Reply {response_id} recorded as {outcome}.", now))
