"""Security audit entries: who opened which case file or document, and which access was refused.

Everything goes into the existing append-only audit_log table (no new table, no migration).

Streamlit runs a page again on every click, so a read would otherwise be written many times.
Reads and refusals are therefore recorded at most once per user, event and detail text within
DEDUPE_MINUTES. Decisions and other changes keep using their own single audit inserts.

Details never contain file paths, stored file names, passwords, tokens or what a person typed
as a login. They name the file by its number and document type only.
"""

import sqlite3
from datetime import datetime, timedelta

DEDUPE_MINUTES = 10

# Event types written by this module.
CASE_FILE_OPENED = "CASE_FILE_OPENED"
DOCUMENT_VIEWED = "DOCUMENT_VIEWED"
DOCUMENT_DOWNLOADED = "DOCUMENT_DOWNLOADED"
DOCUMENT_ANALYSED = "DOCUMENT_READ_FOR_ANALYSIS"
DOCUMENT_INTEGRITY_FAILED = "DOCUMENT_INTEGRITY_FAILED"
ACCESS_DENIED = "ACCESS_DENIED"
SIGN_IN_FAILED = "SIGN_IN_FAILED"
SIGN_IN_THROTTLED = "SIGN_IN_THROTTLED"
ACCOUNT_LOCKED = "ACCOUNT_LOCKED"
SIGNED_OUT = "SIGNED_OUT"
SIGNED_OUT_EVERYWHERE = "SIGNED_OUT_EVERYWHERE"


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


def record(db: sqlite3.Connection, user_id: int | None, event_type: str, details: str,
           application_id: str | None = None, dedupe: bool = False) -> bool:
    """Add one audit entry. Returns False when an identical recent entry made it unnecessary.

    Inside a transaction the caller already opened, the entry joins that transaction (it is
    committed or rolled back with it). Otherwise it is committed straight away.
    """
    now = _now()
    details = " ".join(str(details).split())[:500]
    if application_id is not None and not db.execute(
            "SELECT 1 FROM applications WHERE application_id = ?", (application_id,)).fetchone():
        application_id = None  # a probe for an unknown id is still logged, without a broken reference
    if dedupe:
        since = (now - timedelta(minutes=DEDUPE_MINUTES)).isoformat(timespec="seconds")
        recent = db.execute(
            "SELECT 1 FROM audit_log WHERE event_type = ? AND details = ? AND created_at >= ? "
            "AND user_id IS ? LIMIT 1", (event_type, details, since, user_id)).fetchone()
        if recent:
            return False
    args = (user_id, application_id, event_type, details, now.isoformat(timespec="seconds"))
    sql = ("INSERT INTO audit_log (user_id, application_id, event_type, details, created_at) "
           "VALUES (?, ?, ?, ?, ?)")
    if db.in_transaction:
        db.execute(sql, args)
    else:
        with db:
            db.execute(sql, args)
    return True
