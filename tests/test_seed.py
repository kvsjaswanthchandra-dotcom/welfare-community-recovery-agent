"""Tests for the synthetic dataset and seed script. Everything is made up."""

from datetime import date

import pytest

from src.database import connect, create_tables
from src.document_checks import check_documents
from src.generate_data import build_dataset
from src.issue_service import sync_issues
from src.monitor import check_delay
from src.seed import DEMO_DATE, read_dataset, seed, verify
from src.validation import PROJECT_ROOT, SCHEME_RULES_PATH, load_json

RULES = load_json(SCHEME_RULES_PATH)
TABLES = ["applicants", "users", "applications", "documents", "stage_events",
          "issues", "recovery_actions"]


@pytest.fixture
def db():
    connection = connect(":memory:")
    create_tables(connection)
    seed(connection)
    yield connection
    connection.close()


def counts(db):
    return {t: db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}


def test_seeded_database_passes_every_check(db):
    results = verify(db)
    assert [name for name, passed in results.items() if not passed] == []


def test_seeding_again_adds_nothing(db):
    before = counts(db)
    assert seed(db) == 0
    assert counts(db) == before


def test_saved_files_match_the_generator():
    assert read_dataset() == build_dataset()


@pytest.mark.parametrize("days, expected", [(8, []), (9, ["WF_STAGE_OVERDUE"])])
def test_bank_limit_is_passed_only_after_day_eight(days, expected):
    event = {"event_id": 1, "event_type": "STAGE_ENTERED", "stage": "BANK_PROCESSING",
             "owner": "BANK", "reason_code": "BANK_BATCH_PENDING",
             "occurred_at": "2026-11-01T10:00:00"}
    found = check_delay([event], RULES, date(2026, 11, 1 + days))
    assert [f.code for f, _, _ in found] == expected


@pytest.mark.parametrize(
    "actual_type, name, issued, expected",
    [
        # Expired and wrong name on the right document.
        ("IDENTITY_PROOF", "Other Name", "2000-01-01", ["DOC_EXPIRED", "DOC_NAME_MISMATCH"]),
        # Wrong type does not hide the name or, where a validity is known, the expiry.
        ("INCOME_CERTIFICATE", "Other Name", "2000-01-01",
         ["DOC_WRONG_TYPE", "DOC_EXPIRED", "DOC_NAME_MISMATCH"]),
        # No validity is known for a ration card, so expiry is not guessed.
        ("RATION_CARD", "Test Person", "2000-01-01", ["DOC_WRONG_TYPE"]),
    ],
)
def test_every_independent_document_problem_is_reported(actual_type, name, issued, expected):
    rules = {"required_documents": {
        "IDENTITY_PROOF": RULES["required_documents"]["IDENTITY_PROOF"]}}
    if actual_type != "IDENTITY_PROOF" and actual_type in RULES["required_documents"]:
        rules["required_documents"][actual_type] = RULES["required_documents"][actual_type]
    document = {"document_id": 1, "required_type": "IDENTITY_PROOF", "actual_type": actual_type,
                "name_on_document": name, "issue_date": issued, "recorded_at": "2026-01-01"}
    found = check_documents("Test Person", [document], rules, date(2026, 12, 8))
    assert [f.code for f, _ in found if f.field == "IDENTITY_PROOF"] == expected


def test_delay_reasons_in_the_data_are_listed():
    listed = set(load_json(PROJECT_ROOT / "data" / "config" / "delay_reasons.json"))
    used = {e["reason_code"] for e in read_dataset()["stage_events"] if e["reason_code"]}
    assert used <= listed


def delay_rows(db, application_id):
    return [tuple(r) for r in db.execute(
        "SELECT i.issue_code, i.status, i.owner, r.action_type FROM issues i "
        "LEFT JOIN recovery_actions r USING (issue_id) "
        "WHERE i.application_id = ? ORDER BY i.issue_id", (application_id,))]


def test_a_reason_recorded_later_leaves_one_follow_up(db):
    # APP047 is an unexplained delay with no recorded owner.
    assert delay_rows(db, "APP047") == [
        ("WF_STAGE_OVERDUE", "OPEN", "UNKNOWN", None),
        ("WF_STALL_UNEXPLAINED", "OPEN", "UNKNOWN", "INVESTIGATE"),
    ]
    stage = db.execute("SELECT stage FROM stage_events WHERE application_id = 'APP047' "
                       "ORDER BY occurred_at DESC").fetchone()["stage"]
    db.execute(
        "INSERT INTO stage_events (application_id, event_type, stage, owner, reason_code, "
        "occurred_at) VALUES ('APP047', 'STAGE_UPDATED', ?, 'DEPARTMENT', "
        "'BANK_BATCH_PENDING', ?)", (stage, f"{DEMO_DATE}T12:00:00"))
    sync_issues(db, "APP047", DEMO_DATE)
    sync_issues(db, "APP047", DEMO_DATE)  # running again adds nothing

    assert delay_rows(db, "APP047") == [
        ("WF_STAGE_OVERDUE", "OPEN", "DEPARTMENT", "SEND_FOLLOW_UP"),
        ("WF_STALL_UNEXPLAINED", "RESOLVED", "UNKNOWN", "INVESTIGATE"),
    ]


def test_unknown_owner_is_never_filled_in(db):
    owners = db.execute(
        "SELECT DISTINCT owner FROM issues WHERE issue_code = 'WF_STALL_UNEXPLAINED'")
    assert [r["owner"] for r in owners] == ["UNKNOWN"]
