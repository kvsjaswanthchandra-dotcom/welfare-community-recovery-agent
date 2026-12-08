"""Tests for src/database.py. They use a temporary database in memory."""

import sqlite3

import pytest

from src.database import connect, create_tables

NOW = "2026-12-04T10:00:00"


@pytest.fixture
def db():
    """A fresh database with one synthetic applicant and application."""
    connection = connect(":memory:")
    create_tables(connection)
    connection.execute(
        "INSERT INTO applicants VALUES ('CIT-1', 'Test Person', '1990-01-01', '9000000000', 'Demo', NULL)"
    )
    connection.execute(
        "INSERT INTO applications VALUES ('APP-1', 'CIT-1', 'AP-CLSS', 'SMALL_BUSINESS', "
        "120000, '2026-11-01', 'ACTIVE', NULL, NULL, NULL)"
    )
    yield connection
    connection.close()


def add_stage_event(db, application_id="APP-1"):
    db.execute(
        "INSERT INTO stage_events (application_id, event_type, stage, occurred_at) "
        "VALUES (?, 'STAGE_ENTERED', 'SUBSIDY_RELEASE', ?)",
        (application_id, NOW),
    )


def test_all_nine_tables_exist(db):
    rows = db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    assert {row["name"] for row in rows} == {
        "applicants", "users", "applications", "documents", "stage_events",
        "issues", "recovery_actions", "llm_calls", "audit_log",
    }


def test_creating_tables_again_keeps_the_data(db):
    create_tables(db)
    assert db.execute("SELECT COUNT(*) FROM applications").fetchone()[0] == 1


def test_unknown_application_is_refused(db):
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        add_stage_event(db, "NOT-REAL")


def test_missing_owner_and_reason_stay_empty(db):
    add_stage_event(db)
    row = db.execute("SELECT owner, reason_code FROM stage_events").fetchone()
    assert (row["owner"], row["reason_code"]) == (None, None)


def test_invalid_role_is_refused(db):
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        db.execute("INSERT INTO users (display_name, role) VALUES ('X', 'BOSS')")


@pytest.mark.parametrize("table", ["stage_events", "audit_log"])
def test_history_cannot_be_changed_or_deleted(db, table):
    add_stage_event(db)
    db.execute(
        "INSERT INTO audit_log (event_type, details, created_at) VALUES ('TEST', 'x', ?)", (NOW,)
    )
    with pytest.raises(sqlite3.IntegrityError, match="cannot be changed"):
        db.execute(f"UPDATE {table} SET event_type = event_type")
    with pytest.raises(sqlite3.IntegrityError, match="cannot be deleted"):
        db.execute(f"DELETE FROM {table}")
