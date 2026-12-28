"""Creates the SQLite database described in docs/ER_DIAGRAM.md.

Goes in:   the path of the database file.
Comes out: an open connection, and the 9 empty tables.

Run "python -m src.database" from the project folder to create data/app.db.
Dates are saved as text, for example 2026-12-04 or 2026-12-04T10:30:00.
"""

import os
import sqlite3
from pathlib import Path

from src import app_mode

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PRODUCTION_PATH = PROJECT_ROOT / "data" / "app.db"
# Demo mode keeps its own database (and uploads, see upload_service) in a separate folder, so the
# demo can never open or change the production database. WELFARE_DB_PATH overrides both (testing).
DEMO_DIR = PROJECT_ROOT / "data" / "demo"
DATABASE_PATH = Path(os.environ.get("WELFARE_DB_PATH")
                     or (DEMO_DIR / "app.db" if app_mode.is_demo() else PRODUCTION_PATH))

# SQLite header field (PRAGMA application_id) that marks a database built in demo mode. It is
# not a table or column, so the schema is unchanged. Demo mode refuses any other database.
DEMO_MARK = 0x57524431  # "WRD1"

# NOT NULL means the value is required. REFERENCES makes a foreign key.
SCHEMA = """
CREATE TABLE IF NOT EXISTS applicants (
    applicant_id  TEXT PRIMARY KEY NOT NULL,
    name          TEXT NOT NULL,
    date_of_birth TEXT NOT NULL,
    mobile        TEXT NOT NULL,
    district      TEXT NOT NULL,
    locality      TEXT
);

CREATE TABLE IF NOT EXISTS users (
    user_id      INTEGER PRIMARY KEY,
    applicant_id TEXT UNIQUE REFERENCES applicants(applicant_id),  -- empty for staff
    display_name TEXT NOT NULL,
    role         TEXT NOT NULL
        CHECK (role IN ('CITIZEN', 'CASE_WORKER', 'SUPERVISOR', 'DEMO_ADMIN'))
);

CREATE TABLE IF NOT EXISTS applications (
    application_id          TEXT PRIMARY KEY NOT NULL,
    applicant_id            TEXT NOT NULL REFERENCES applicants(applicant_id),
    scheme_id               TEXT NOT NULL,
    livelihood_sector       TEXT NOT NULL,
    annual_household_income REAL NOT NULL,
    application_date        TEXT NOT NULL,
    application_status      TEXT NOT NULL
        CHECK (application_status IN
               ('SUBMITTED', 'ACTIVE', 'WITHDRAWN_BY_APPLICANT', 'CLOSED')),
    bank_reference          TEXT,
    ifsc_reference          TEXT,
    bank_account_status     TEXT
);

CREATE TABLE IF NOT EXISTS documents (
    document_id      INTEGER PRIMARY KEY,
    application_id   TEXT NOT NULL REFERENCES applications(application_id),
    required_type    TEXT NOT NULL,
    actual_type      TEXT NOT NULL,
    name_on_document TEXT NOT NULL,
    issue_date       TEXT,
    status           TEXT NOT NULL
        CHECK (status IN ('RECEIVED', 'VERIFIED', 'REJECTED', 'REPLACED')),
    recorded_at      TEXT NOT NULL
);

-- The current stage is the latest STAGE_ENTERED row of an application.
-- An empty owner or reason_code means it was not recorded. Never guess it.
CREATE TABLE IF NOT EXISTS stage_events (
    event_id            INTEGER PRIMARY KEY,
    application_id      TEXT NOT NULL REFERENCES applications(application_id),
    recorded_by_user_id INTEGER REFERENCES users(user_id),
    event_type          TEXT NOT NULL
        CHECK (event_type IN ('STAGE_ENTERED', 'STAGE_UPDATED')),
    stage               TEXT NOT NULL,
    owner               TEXT,
    reason_code         TEXT,
    occurred_at         TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS issues (
    issue_id       INTEGER PRIMARY KEY,
    application_id TEXT NOT NULL REFERENCES applications(application_id),
    document_id    INTEGER REFERENCES documents(document_id),
    event_id       INTEGER REFERENCES stage_events(event_id),
    issue_code     TEXT NOT NULL,
    field          TEXT,
    evidence       TEXT NOT NULL,
    priority       TEXT NOT NULL CHECK (priority IN ('P1', 'P2', 'P3', 'P4')),
    owner          TEXT NOT NULL
        CHECK (owner IN ('APPLICANT', 'CASE_WORKER', 'DEPARTMENT', 'BANK', 'UNKNOWN')),
    status         TEXT NOT NULL
        CHECK (status IN ('OPEN', 'AWAITING_VERIFICATION', 'RESOLVED', 'WAIVED')),
    detected_at    TEXT NOT NULL,
    resolved_at    TEXT
);

CREATE TABLE IF NOT EXISTS recovery_actions (
    action_id           INTEGER PRIMARY KEY,
    issue_id            INTEGER NOT NULL REFERENCES issues(issue_id),
    assigned_to_user_id INTEGER REFERENCES users(user_id),
    reviewed_by_user_id INTEGER REFERENCES users(user_id),
    action_type         TEXT NOT NULL,
    description         TEXT NOT NULL,
    approval_status     TEXT NOT NULL
        CHECK (approval_status IN ('PENDING', 'APPROVED', 'REJECTED')),
    approved_message    TEXT,  -- only wording that a person has approved
    created_at          TEXT NOT NULL,
    reviewed_at         TEXT,
    completed_at        TEXT
);

-- AI text stays here, apart from the recorded facts.
CREATE TABLE IF NOT EXISTS llm_calls (
    llm_call_id          INTEGER PRIMARY KEY,
    application_id       TEXT NOT NULL REFERENCES applications(application_id),
    action_id            INTEGER REFERENCES recovery_actions(action_id),
    requested_by_user_id INTEGER NOT NULL REFERENCES users(user_id),
    purpose              TEXT NOT NULL
        CHECK (purpose IN ('CASE_SUMMARY', 'FOLLOW_UP_DRAFT', 'CITIZEN_WORDING')),
    model_name           TEXT NOT NULL,
    context_json         TEXT NOT NULL,
    response_text        TEXT,
    validation_status    TEXT NOT NULL
        CHECK (validation_status IN ('PASSED', 'FAILED', 'ERROR')),
    created_at           TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    audit_id       INTEGER PRIMARY KEY,
    user_id        INTEGER REFERENCES users(user_id),  -- empty if the system did it
    application_id TEXT REFERENCES applications(application_id),
    event_type     TEXT NOT NULL,
    details        TEXT NOT NULL,
    created_at     TEXT NOT NULL
);

-- History can be added to, but not changed or deleted.
CREATE TRIGGER IF NOT EXISTS stage_events_no_update BEFORE UPDATE ON stage_events
BEGIN SELECT RAISE(ABORT, 'stage_events cannot be changed'); END;
CREATE TRIGGER IF NOT EXISTS stage_events_no_delete BEFORE DELETE ON stage_events
BEGIN SELECT RAISE(ABORT, 'stage_events cannot be deleted'); END;
CREATE TRIGGER IF NOT EXISTS audit_log_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log cannot be changed'); END;
CREATE TRIGGER IF NOT EXISTS audit_log_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log cannot be deleted'); END;
"""


def connect(path: Path | str = DATABASE_PATH) -> sqlite3.Connection:
    """Open the database. Always use this instead of sqlite3.connect()."""
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row  # lets us write row["name"]
    # SQLite ignores foreign keys unless this is switched on for each connection.
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def mark_as_demo(connection: sqlite3.Connection) -> None:
    connection.execute(f"PRAGMA application_id = {DEMO_MARK}")


def is_demo_database(connection: sqlite3.Connection) -> bool:
    return connection.execute("PRAGMA application_id").fetchone()[0] == DEMO_MARK


def has_records(connection: sqlite3.Connection) -> bool:
    try:
        return connection.execute("SELECT 1 FROM users LIMIT 1").fetchone() is not None
    except sqlite3.Error:
        return False


def create_tables(connection: sqlite3.Connection) -> None:
    """Create any missing tables. Running it again does not remove data."""
    connection.executescript(SCHEMA)


if __name__ == "__main__":
    database = connect()
    create_tables(database)
    database.close()
    print(f"Database ready: {DATABASE_PATH}")
