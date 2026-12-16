"""Central authorization: which role may do what, and on which application or document.

Every check reads the role from the users table, never from the screen, a cookie or a token.
Service functions call these checks before they read or change anything; page menus are only
a convenience. A refused check raises AccessDenied and leaves an ACCESS_DENIED audit entry.

Rules for case files and documents (decision of 2026-12, Phase 1 security work)
  * Citizen      only their own applications, drafts and files.
  * Case Worker  the full case file and original documents of applications assigned to them.
                 An unassigned application shows only a masked summary until it is claimed or a
                 supervisor assigns it. Another case worker's application is refused.
  * Supervisor   every submitted application and its documents (read), plus decisions and
                 assignments. Never a citizen's unsubmitted draft files.
"""

import sqlite3

from src import audit
from src.citizen_service import AccessDenied

CITIZEN, CASE_WORKER, SUPERVISOR = "CITIZEN", "CASE_WORKER", "SUPERVISOR"
STAFF = (CASE_WORKER, SUPERVISOR)

# Role -> permissions. Ownership and assignment are checked separately, per record.
PERMISSIONS: dict[str, frozenset[str]] = {
    CITIZEN: frozenset({
        "profile:own", "scheme:read", "eligibility:check", "application:create", "application:read:own",
        "document:upload:own", "document:read:own", "correction:reply:own",
    }),
    CASE_WORKER: frozenset({
        "scheme:read", "queue:read", "case:claim", "case:summary:unassigned", "case:read:assigned",
        "document:read:assigned", "document:analyse:assigned", "document:review:assigned",
        "case:write:assigned",
    }),
    SUPERVISOR: frozenset({
        "scheme:read", "case:read:all", "document:read:all", "recommendation:decide", "case:assign",
        "audit:read:all", "system:status",
    }),
}

DOCUMENT_PURPOSES = ("VIEW", "DOWNLOAD", "ANALYSE", "CHECK")


def role_of(db: sqlite3.Connection, user_id: int | None) -> str | None:
    if user_id is None:
        return None
    row = db.execute("SELECT role FROM users WHERE user_id = ?", (user_id,)).fetchone()
    return row["role"] if row else None


def has_permission(role: str | None, permission: str) -> bool:
    return permission in PERMISSIONS.get(role or "", frozenset())


def deny(db: sqlite3.Connection, user_id: int | None, message: str, what: str,
         application_id: str | None = None) -> AccessDenied:
    """Record the refusal (once per few minutes for the same thing) and return the exception to raise."""
    try:
        audit.record(db, user_id, audit.ACCESS_DENIED, f"Refused: {what}", application_id, dedupe=True)
    except sqlite3.Error:
        pass  # a failed audit write must never turn a refusal into an allow, or show a database error
    return AccessDenied(message)


def require_permission(db: sqlite3.Connection, user_id: int, permission: str) -> str:
    role = role_of(db, user_id)
    if not has_permission(role, permission):
        raise deny(db, user_id, "You do not have permission for this action.", f"permission {permission}")
    return role


# --- applications ---------------------------------------------------------------------------------


def _assignee(db: sqlite3.Connection, application_id: str) -> int | None:
    from src import case_service  # local import: case_service imports this module
    return case_service.assignee(db, application_id)


def _application_exists(db: sqlite3.Connection, application_id: str) -> bool:
    return db.execute("SELECT 1 FROM applications WHERE application_id = ?", (application_id,)).fetchone() is not None


def _owns_application(db: sqlite3.Connection, user_id: int, application_id: str) -> bool:
    return db.execute("SELECT 1 FROM applications a JOIN users u ON u.applicant_id = a.applicant_id "
                      "WHERE a.application_id = ? AND u.user_id = ? AND u.role = 'CITIZEN'",
                      (application_id, user_id)).fetchone() is not None


def can_open_case_file(db: sqlite3.Connection, user_id: int, application_id: str) -> bool:
    """True if this user may see the FULL case file. Writes nothing (safe for sidebars and lists)."""
    role = role_of(db, user_id)
    if not application_id or not _application_exists(db, application_id):
        return False
    if role == SUPERVISOR:
        return True
    if role == CASE_WORKER:
        return _assignee(db, application_id) == user_id
    return False


def require_case_file(db: sqlite3.Connection, user_id: int, application_id: str) -> str:
    """Full case-file access for staff. Returns the role. Unassigned cases are refused for case workers."""
    role = role_of(db, user_id)
    if role not in STAFF:
        raise deny(db, user_id, "Only staff can open a case file.", f"case file {application_id}", application_id)
    if not _application_exists(db, application_id):
        raise deny(db, user_id, "No such application.", f"case file {application_id} (unknown)")
    if role == CASE_WORKER:
        owner = _assignee(db, application_id)
        if owner is None:
            raise deny(db, user_id, "Take this case (or ask a supervisor to assign it) before opening its full "
                       "details. Until then only a summary is shown.", f"unassigned case file {application_id}",
                       application_id)
        if owner != user_id:
            raise deny(db, user_id, "This application is assigned to another case worker.",
                       f"case file {application_id} assigned to another case worker", application_id)
    return role


def record_case_file_opened(db: sqlite3.Connection, user_id: int, application_id: str) -> None:
    audit.record(db, user_id, audit.CASE_FILE_OPENED, f"Case file {application_id} opened.", application_id,
                 dedupe=True)


# --- documents ------------------------------------------------------------------------------------


def require_document(db: sqlite3.Connection, user_id: int, file_id: int, purpose: str = "VIEW") -> sqlite3.Row:
    """Check access to one uploaded file BEFORE any byte of it is read. Returns its uploaded_files row.

    Citizen: only their own files. Case worker: submitted files of applications assigned to them.
    Supervisor: any submitted file. Draft files stay private to the citizen.
    """
    if purpose not in DOCUMENT_PURPOSES:
        raise ValueError(f"Unknown document purpose {purpose!r}")
    role = role_of(db, user_id)
    row = db.execute("SELECT * FROM uploaded_files WHERE file_id = ?", (file_id,)).fetchone()
    application_id = row["application_id"] if row else None
    what = f"file {file_id} ({purpose.lower()})"
    if role == CITIZEN:
        if row is None or row["owner_user_id"] != user_id:
            raise deny(db, user_id, "That file is not one of yours.", what)
        return row
    if role not in STAFF:
        raise deny(db, user_id, "Only case workers and supervisors can open submitted documents.", what)
    if row is None or application_id is None:
        raise deny(db, user_id, "That file is not part of a submitted application.", what)
    if role == CASE_WORKER:
        owner = _assignee(db, application_id)
        if owner is None:
            raise deny(db, user_id, "Take this case before opening its documents.",
                       f"{what} on unassigned application", application_id)
        if owner != user_id:
            raise deny(db, user_id, "This document is not on one of your cases.",
                       f"{what} on another case worker's application", application_id)
    return row


def record_document_access(db: sqlite3.Connection, user_id: int, row: sqlite3.Row, purpose: str) -> None:
    """Log a staff read of a document. Citizens reading their own files are not logged (no third party)."""
    if role_of(db, user_id) not in STAFF:
        return
    event = {"VIEW": audit.DOCUMENT_VIEWED, "CHECK": audit.DOCUMENT_VIEWED, "DOWNLOAD": audit.DOCUMENT_DOWNLOADED,
             "ANALYSE": audit.DOCUMENT_ANALYSED}[purpose]
    audit.record(db, user_id, event, f"File {row['file_id']} ({row['required_type']}) {purpose.lower()}.",
                 row["application_id"], dedupe=purpose != "DOWNLOAD")
