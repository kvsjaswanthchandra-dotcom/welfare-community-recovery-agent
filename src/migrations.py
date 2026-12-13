"""Additive, versioned database migrations (Stage 2 and later).

Goes in:   an open connection.
Comes out: the new tables, and a row in schema_migrations for each migration applied.

Rules this file follows:
  * Only CREATE ... IF NOT EXISTS. No existing table, column or row is altered or removed.
  * Each migration runs in one transaction. If any statement fails, nothing is kept.
  * fingerprint() lets a caller prove the nine original tables are unchanged.

Use "python -m src.migrate" for the safe path (backup, dry run, comparison).
"""

import hashlib
import sqlite3
from datetime import datetime

# The nine tables that existed before Stage 2. Their contents must never change here.
# Tables created by an earlier migration that a later one may extend with new columns.
ADDITIVELY_EXTENDED = {"user_credentials"}
ORIGINAL_TABLES = ["applicants", "users", "applications", "documents", "stage_events",
                   "issues", "recovery_actions", "llm_calls", "audit_log"]

# One migration per build step, so each step adds only what it needs.
MIGRATIONS: list[tuple[int, str, str]] = [
    (1, "credentials_and_sessions", """
CREATE TABLE IF NOT EXISTS user_credentials (
    user_id         INTEGER PRIMARY KEY REFERENCES users(user_id),
    citizen_id      TEXT UNIQUE,            -- CIT076, CIT077 ... empty for staff
    login_id        TEXT NOT NULL UNIQUE,   -- lower-cased email, or a 10-digit mobile number
    login_kind      TEXT NOT NULL CHECK (login_kind IN ('EMAIL', 'MOBILE')),
    password_hash   TEXT NOT NULL,          -- scrypt$N$r$p$salt$hash. Never plaintext.
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until    TEXT,
    is_demo         INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0, 1)),
    created_at      TEXT NOT NULL,
    last_login_at   TEXT
);

CREATE TABLE IF NOT EXISTS user_sessions (
    session_hash TEXT PRIMARY KEY,          -- hash of the token. The token stays in the browser session.
    user_id      INTEGER NOT NULL REFERENCES users(user_id),
    created_at   TEXT NOT NULL,
    expires_at   TEXT NOT NULL,
    revoked_at   TEXT
);
"""),
    (2, "citizen_profiles", """
-- One profile per account: the primary key is the user_id.
CREATE TABLE IF NOT EXISTS citizen_profiles (
    user_id            INTEGER PRIMARY KEY REFERENCES users(user_id),
    full_name          TEXT NOT NULL,
    date_of_birth      TEXT,
    mobile             TEXT,
    email              TEXT,
    address_line       TEXT,
    city_village       TEXT,
    district           TEXT,
    state              TEXT NOT NULL DEFAULT 'Telangana (demo)',
    pin_code           TEXT,
    occupation         TEXT,
    livelihood_sector  TEXT,
    employment_details TEXT,
    household_size     INTEGER CHECK (household_size BETWEEN 1 AND 30),
    income_band        TEXT CHECK (income_band IN ('B1', 'B2', 'B3', 'B4', 'B5', 'B6')),
    completed_at       TEXT,                -- empty until every required field is valid
    created_at         TEXT NOT NULL,
    updated_at         TEXT NOT NULL
);
"""),
    (3, "eligibility_and_ai_log", """
CREATE TABLE IF NOT EXISTS eligibility_checks (
    check_id       INTEGER PRIMARY KEY,
    user_id        INTEGER NOT NULL REFERENCES users(user_id),
    scheme_id      TEXT NOT NULL,
    scheme_version TEXT NOT NULL,
    answers_json   TEXT NOT NULL,
    result_json    TEXT NOT NULL,           -- Python's result for each criterion
    outcome        TEXT NOT NULL
        CHECK (outcome IN ('PRELIMINARY_SATISFIED', 'NOT_SATISFIED', 'MORE_INFO')),
    checked_at     TEXT NOT NULL
);

-- Every real AI call, whether it worked or not. llm_calls is left as it was.
CREATE TABLE IF NOT EXISTS ai_calls (
    ai_call_id     INTEGER PRIMARY KEY,
    user_id        INTEGER REFERENCES users(user_id),
    application_id TEXT REFERENCES applications(application_id),
    purpose        TEXT NOT NULL,
    model_name     TEXT NOT NULL,
    input_json     TEXT NOT NULL,
    output_json    TEXT,
    status         TEXT NOT NULL
        CHECK (status IN ('OK', 'INVALID_OUTPUT', 'ERROR', 'NOT_CONNECTED')),
    error_text     TEXT,
    created_at     TEXT NOT NULL
);
"""),
    (4, "drafts_details_uploads", """
CREATE TABLE IF NOT EXISTS application_drafts (
    draft_id                 TEXT PRIMARY KEY,          -- DRF-0001
    user_id                  INTEGER NOT NULL REFERENCES users(user_id),
    scheme_id                TEXT NOT NULL,
    scheme_version           TEXT NOT NULL,
    form_json                TEXT NOT NULL,
    status                   TEXT NOT NULL DEFAULT 'OPEN'
        CHECK (status IN ('OPEN', 'SUBMITTED', 'DISCARDED')),
    submitted_application_id TEXT REFERENCES applications(application_id),
    created_at               TEXT NOT NULL,
    updated_at               TEXT NOT NULL
);
-- Drafts stay editable: nothing blocks an UPDATE of an OPEN draft.
CREATE UNIQUE INDEX IF NOT EXISTS one_open_draft_per_scheme
    ON application_drafts (user_id, scheme_id) WHERE status = 'OPEN';

-- A frozen copy of what was submitted. Corrections will go in a separate table later.
CREATE TABLE IF NOT EXISTS application_details (
    application_id       TEXT PRIMARY KEY REFERENCES applications(application_id),
    user_id              INTEGER NOT NULL REFERENCES users(user_id),
    scheme_id            TEXT NOT NULL,
    scheme_version       TEXT NOT NULL,
    snapshot_json        TEXT NOT NULL,
    eligibility_check_id INTEGER REFERENCES eligibility_checks(check_id),
    submitted_at         TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS uploaded_files (
    file_id        INTEGER PRIMARY KEY,
    owner_user_id  INTEGER NOT NULL REFERENCES users(user_id),
    draft_id       TEXT REFERENCES application_drafts(draft_id),
    application_id TEXT REFERENCES applications(application_id),
    document_id    INTEGER REFERENCES documents(document_id),   -- set on submission
    required_type  TEXT NOT NULL,
    original_name  TEXT NOT NULL,
    stored_name    TEXT NOT NULL UNIQUE,   -- random name. The citizen's file name is never a path.
    mime_type      TEXT NOT NULL,
    size_bytes     INTEGER NOT NULL,
    sha256         TEXT NOT NULL,
    status         TEXT NOT NULL CHECK (status IN ('UPLOADED', 'REPLACED', 'REMOVED')),
    uploaded_at    TEXT NOT NULL
);

CREATE TRIGGER IF NOT EXISTS application_details_no_update BEFORE UPDATE ON application_details
BEGIN SELECT RAISE(ABORT, 'submitted application details cannot be changed'); END;
CREATE TRIGGER IF NOT EXISTS application_details_no_delete BEFORE DELETE ON application_details
BEGIN SELECT RAISE(ABORT, 'submitted application details cannot be deleted'); END;

-- One open application per citizen per scheme. AP-CLSS (legacy data) is exempt.
CREATE TRIGGER IF NOT EXISTS applications_one_open_per_scheme BEFORE INSERT ON applications
WHEN NEW.scheme_id <> 'AP-CLSS' AND NEW.application_status IN ('SUBMITTED', 'ACTIVE')
 AND EXISTS (SELECT 1 FROM applications
             WHERE applicant_id = NEW.applicant_id AND scheme_id = NEW.scheme_id
               AND application_status IN ('SUBMITTED', 'ACTIVE'))
BEGIN SELECT RAISE(ABORT, 'This citizen already has an open application for this scheme'); END;

CREATE TRIGGER IF NOT EXISTS drafts_not_while_application_open BEFORE INSERT ON application_drafts
WHEN NEW.status = 'OPEN' AND NEW.scheme_id <> 'AP-CLSS'
 AND EXISTS (SELECT 1 FROM applications a JOIN users u ON u.applicant_id = a.applicant_id
             WHERE u.user_id = NEW.user_id AND a.scheme_id = NEW.scheme_id
               AND a.application_status IN ('SUBMITTED', 'ACTIVE'))
BEGIN SELECT RAISE(ABORT, 'This citizen already has an open application for this scheme'); END;
"""),
    (5, "staff_accounts", """
-- Staff sign in with the same credentials table. is_active lets an admin switch an account off.
ALTER TABLE user_credentials ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1));
"""),
    (6, "document_intelligence", """
-- One row per inspection run of one uploaded file. OCR text, Python comparisons and the AI
-- reading are stored in separate columns so each stays labelled by where it came from.
CREATE TABLE IF NOT EXISTS document_analyses (
    analysis_id          INTEGER PRIMARY KEY,
    file_id              INTEGER NOT NULL REFERENCES uploaded_files(file_id),
    application_id       TEXT NOT NULL REFERENCES applications(application_id),
    document_id          INTEGER REFERENCES documents(document_id),
    requested_by_user_id INTEGER NOT NULL REFERENCES users(user_id),
    ocr_status           TEXT NOT NULL CHECK (ocr_status IN ('DONE', 'NO_TEXT', 'UNAVAILABLE', 'FAILED')),
    ocr_engine           TEXT,
    ocr_method           TEXT CHECK (ocr_method IN ('IMAGE_OCR', 'PDF_TEXT_LAYER')),
    ocr_text             TEXT,
    ocr_confidence       REAL,
    extracted_json       TEXT NOT NULL,   -- fields Python parsed out of the OCR text
    comparison_json      TEXT NOT NULL,   -- Python comparisons with the application record
    ai_status            TEXT NOT NULL
        CHECK (ai_status IN ('NOT_RUN', 'NOT_CONNECTED', 'OK', 'INVALID_OUTPUT', 'ERROR')),
    ai_call_id           INTEGER REFERENCES ai_calls(ai_call_id),
    ai_json              TEXT,            -- validated AI reading, never trusted as fact
    created_at           TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS document_findings (
    finding_id          INTEGER PRIMARY KEY,
    analysis_id         INTEGER NOT NULL REFERENCES document_analyses(analysis_id),
    application_id      TEXT NOT NULL REFERENCES applications(application_id),
    file_id             INTEGER NOT NULL REFERENCES uploaded_files(file_id),
    source              TEXT NOT NULL CHECK (source IN ('PYTHON', 'OCR', 'AI')),
    code                TEXT NOT NULL,
    field               TEXT,
    severity            TEXT NOT NULL CHECK (severity IN ('INFO', 'WARNING', 'PROBLEM')),
    expected            TEXT,
    observed            TEXT,
    message             TEXT NOT NULL,
    review_status       TEXT NOT NULL DEFAULT 'PROPOSED'
        CHECK (review_status IN ('PROPOSED', 'CONFIRMED', 'DISMISSED')),
    reviewed_by_user_id INTEGER REFERENCES users(user_id),
    reviewed_at         TEXT,
    review_note         TEXT
);
"""),
    (7, "case_work_and_decisions", """
CREATE TABLE IF NOT EXISTS case_assignments (
    application_id      TEXT PRIMARY KEY REFERENCES applications(application_id),
    case_worker_id      INTEGER NOT NULL REFERENCES users(user_id),
    assigned_by_user_id INTEGER REFERENCES users(user_id),
    assigned_at         TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS case_notes (
    note_id        INTEGER PRIMARY KEY,
    application_id TEXT NOT NULL REFERENCES applications(application_id),
    author_user_id INTEGER NOT NULL REFERENCES users(user_id),
    kind           TEXT NOT NULL CHECK (kind IN ('INVESTIGATION', 'NOTE')),
    body           TEXT NOT NULL,
    ai_call_id     INTEGER REFERENCES ai_calls(ai_call_id),  -- set if the text started as an AI draft
    created_at     TEXT NOT NULL
);
-- A message asking the citizen to correct something. Nothing reaches the citizen until a
-- case worker verifies it (status VERIFIED); the verified wording is final_text.
CREATE TABLE IF NOT EXISTS correction_requests (
    correction_id       INTEGER PRIMARY KEY,
    application_id      TEXT NOT NULL REFERENCES applications(application_id),
    finding_id          INTEGER REFERENCES document_findings(finding_id),
    drafted_by_user_id  INTEGER NOT NULL REFERENCES users(user_id),
    draft_text          TEXT NOT NULL,
    ai_call_id          INTEGER REFERENCES ai_calls(ai_call_id),
    status              TEXT NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT', 'VERIFIED', 'WITHDRAWN')),
    final_text          TEXT,
    verified_by_user_id INTEGER REFERENCES users(user_id),
    verified_at         TEXT,
    created_at          TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS recommendations (
    rec_id             INTEGER PRIMARY KEY,
    application_id     TEXT NOT NULL REFERENCES applications(application_id),
    kind               TEXT NOT NULL CHECK (kind IN ('RECOVERY_PLAN', 'ESCALATION', 'APPLICATION_OUTCOME')),
    proposed_outcome   TEXT CHECK (proposed_outcome IN ('APPROVE', 'REJECT')),
    summary            TEXT NOT NULL,
    rationale          TEXT NOT NULL,
    created_by_user_id INTEGER NOT NULL REFERENCES users(user_id),
    ai_call_id         INTEGER REFERENCES ai_calls(ai_call_id),
    status             TEXT NOT NULL DEFAULT 'SUBMITTED'
        CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'RETURNED', 'WITHDRAWN')),
    created_at         TEXT NOT NULL,
    decided_at         TEXT
);
-- One waiting recommendation of each kind per application.
CREATE UNIQUE INDEX IF NOT EXISTS one_waiting_recommendation
    ON recommendations(application_id, kind) WHERE status = 'SUBMITTED';
CREATE TABLE IF NOT EXISTS supervisor_decisions (
    decision_id        INTEGER PRIMARY KEY,
    rec_id             INTEGER NOT NULL REFERENCES recommendations(rec_id),
    supervisor_user_id INTEGER NOT NULL REFERENCES users(user_id),
    decision           TEXT NOT NULL CHECK (decision IN ('APPROVE', 'REJECT', 'RETURN')),
    reason             TEXT NOT NULL CHECK (length(trim(reason)) >= 10),
    decided_at         TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS supervisor_decisions_no_update BEFORE UPDATE ON supervisor_decisions
BEGIN SELECT RAISE(ABORT, 'supervisor decisions cannot be changed'); END;
CREATE TRIGGER IF NOT EXISTS supervisor_decisions_no_delete BEFORE DELETE ON supervisor_decisions
BEGIN SELECT RAISE(ABORT, 'supervisor decisions cannot be deleted'); END;
"""),
    (8, "correction_responses", """
-- A citizen's answer to a verified correction message: a replacement document. The case worker
-- then records whether it fixed the problem. Rows are never deleted.
CREATE TABLE IF NOT EXISTS correction_responses (
    response_id         INTEGER PRIMARY KEY,
    correction_id       INTEGER NOT NULL REFERENCES correction_requests(correction_id),
    application_id      TEXT NOT NULL REFERENCES applications(application_id),
    file_id             INTEGER NOT NULL REFERENCES uploaded_files(file_id),
    citizen_note        TEXT,
    status              TEXT NOT NULL DEFAULT 'SUBMITTED' CHECK (status IN ('SUBMITTED', 'ACCEPTED', 'NOT_ACCEPTED')),
    verified_by_user_id INTEGER REFERENCES users(user_id),
    outcome_note        TEXT,
    verified_at         TEXT,
    submitted_at        TEXT NOT NULL
);
"""),
    (9, "citizen_document_checks", """
-- A citizen's own pre-submission check of one uploaded file: Python validation, OCR text and
-- an optional AI reading. Suggestions only; a case worker still verifies after submission.
CREATE TABLE IF NOT EXISTS citizen_document_checks (
    check_id       INTEGER PRIMARY KEY,
    file_id        INTEGER NOT NULL REFERENCES uploaded_files(file_id),
    user_id        INTEGER NOT NULL REFERENCES users(user_id),
    draft_id       TEXT REFERENCES application_drafts(draft_id),
    scheme_id      TEXT NOT NULL,
    required_type  TEXT NOT NULL,
    python_json    TEXT NOT NULL,
    ocr_status     TEXT NOT NULL CHECK (ocr_status IN ('DONE', 'NO_TEXT', 'UNAVAILABLE', 'FAILED')),
    ocr_engine     TEXT,
    ocr_method     TEXT,
    ocr_text       TEXT,
    ocr_confidence REAL,
    extracted_json TEXT NOT NULL,
    ai_status      TEXT NOT NULL
        CHECK (ai_status IN ('NOT_RUN', 'NOT_CONNECTED', 'OK', 'INVALID_OUTPUT', 'ERROR')),
    ai_call_id     INTEGER REFERENCES ai_calls(ai_call_id),
    ai_json        TEXT,
    created_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_citizen_doc_checks_file ON citizen_document_checks(file_id);
"""),
    (10, "document_reviews", """
-- The outcome of the immediate document scan, and the case worker's decision on it.
-- One row per uploaded file. Python sets auto_outcome; only a case worker sets
-- ACCEPTED, REJECTED or REPLACEMENT_REQUESTED, always with a reason.
CREATE TABLE IF NOT EXISTS document_reviews (
    review_id          INTEGER PRIMARY KEY,
    file_id            INTEGER NOT NULL UNIQUE REFERENCES uploaded_files(file_id),
    owner_user_id      INTEGER NOT NULL REFERENCES users(user_id),
    draft_id           TEXT REFERENCES application_drafts(draft_id),
    application_id     TEXT REFERENCES applications(application_id),
    scheme_id          TEXT NOT NULL,
    required_type      TEXT NOT NULL,
    check_id           INTEGER REFERENCES citizen_document_checks(check_id),
    auto_outcome       TEXT NOT NULL CHECK (auto_outcome IN ('PASSED', 'PROBLEM', 'REVIEW')),
    status             TEXT NOT NULL CHECK (status IN ('CHECKS_PASSED', 'BLOCKED', 'PENDING_CASE_WORKER_REVIEW',
                                                       'ACCEPTED', 'REJECTED', 'REPLACEMENT_REQUESTED', 'SUPERSEDED')),
    detected_kind      TEXT,
    reasons_json       TEXT NOT NULL,
    extracted_json     TEXT NOT NULL,
    decided_by_user_id INTEGER REFERENCES users(user_id),
    decision_reason    TEXT,
    decided_at         TEXT,
    created_at         TEXT NOT NULL,
    updated_at         TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_document_reviews_status ON document_reviews(status);
CREATE INDEX IF NOT EXISTS idx_document_reviews_application ON document_reviews(application_id);
"""),
]

LATEST_VERSION = MIGRATIONS[-1][0]


def _ensure_log(connection: sqlite3.Connection) -> None:
    connection.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        "version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)")
    connection.commit()


def applied_versions(connection: sqlite3.Connection) -> set[int]:
    has_log = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_migrations'").fetchone()
    if not has_log:
        return set()
    return {row[0] for row in connection.execute("SELECT version FROM schema_migrations")}


def pending(connection: sqlite3.Connection) -> list[tuple[int, str]]:
    done = applied_versions(connection)
    return [(v, name) for v, name, _ in MIGRATIONS if v not in done]


def apply_pending(connection: sqlite3.Connection) -> list[int]:
    """Apply every migration not yet recorded. Returns the versions applied.

    Each one is a single transaction (BEGIN ... COMMIT in one script), so a failure
    leaves the database exactly as it was before that migration.
    """
    _ensure_log(connection)
    done = applied_versions(connection)
    applied = []
    for version, name, sql in MIGRATIONS:
        if version in done:
            continue
        stamp = datetime.now().isoformat(timespec="seconds")
        script = (f"BEGIN;\n{sql}\nINSERT INTO schema_migrations (version, name, applied_at) "
                  f"VALUES ({version}, '{name}', '{stamp}');\nCOMMIT;")
        try:
            connection.executescript(script)
        except sqlite3.Error:
            if connection.in_transaction:
                connection.rollback()
            raise
        applied.append(version)
    return applied


def fingerprint(connection: sqlite3.Connection, tables: list[str] | None = None) -> dict:
    """Row count and a SHA-256 of every row, for each table. Same data gives the same value."""
    result = {}
    for table in tables or ORIGINAL_TABLES:
        digest = hashlib.sha256()
        count = 0
        for row in connection.execute(f"SELECT * FROM {table} ORDER BY rowid"):
            digest.update(repr(tuple(row)).encode("utf-8"))
            count += 1
        result[table] = {"rows": count, "sha256": digest.hexdigest()}
    return result


def schema_objects(connection: sqlite3.Connection) -> dict[str, str]:
    """name -> sql for every table, index and trigger. Used to prove old ones are unchanged."""
    return {row[0]: row[1] for row in connection.execute(
        "SELECT name, sql FROM sqlite_master WHERE sql IS NOT NULL")}
