"""Security phase 1: central authorization for case files, the masked summary and supervisor-only actions."""

import sqlite3

import pytest

from src import authz, case_service as cases, database, decision_service as decisions
from src.case_service import InvalidInput
from src.citizen_service import AccessDenied
from src.seed import seed
from tests.security_helpers import audit_events, case_workers, submitted_application, supervisor

UNASSIGNED = "APP001"  # unassigned and open in the sample data


@pytest.fixture
def db():
    connection = database.connect(":memory:")
    database.create_tables(connection)
    seed(connection)
    yield connection
    connection.close()


def test_every_role_has_a_permission_set_and_unknown_roles_have_none():
    assert set(authz.PERMISSIONS) == {"CITIZEN", "CASE_WORKER", "SUPERVISOR"}
    assert authz.has_permission("SUPERVISOR", "recommendation:decide")
    assert not authz.has_permission("CASE_WORKER", "recommendation:decide")
    assert not authz.has_permission("CITIZEN", "case:read:assigned")
    assert not authz.has_permission("DEMO_ADMIN", "scheme:read") and not authz.has_permission(None, "scheme:read")


def test_require_permission_refuses_and_audits(db):
    worker = case_workers(db)[0]
    with pytest.raises(AccessDenied):
        authz.require_permission(db, worker, "case:assign")
    assert audit_events(db, "ACCESS_DENIED", worker) == ["Refused: permission case:assign"]


@pytest.mark.parametrize("call", [
    lambda db, u, a: cases.case_file(db, u, a),
    lambda db, u, a: cases.notes(db, u, a),
    lambda db, u, a: cases.corrections(db, u, a),
    lambda db, u, a: cases.recommendations(db, u, a),
    lambda db, u, a: cases.issue_history(db, u, a),
    lambda db, u, a: cases.similar_cases(db, u, a),
])
def test_case_worker_cannot_open_full_details_of_an_unassigned_application(db, call):
    worker = case_workers(db)[0]
    assert cases.assignee(db, UNASSIGNED) is None
    with pytest.raises(AccessDenied, match="Take this case"):
        call(db, worker, UNASSIGNED)
    assert any(UNASSIGNED in d for d in audit_events(db, "ACCESS_DENIED", worker))


def test_unassigned_summary_is_masked(db):
    worker = case_workers(db)[0]
    summary = cases.unassigned_summary(db, worker, UNASSIGNED)
    assert summary["application_id"] == UNASSIGNED and not summary["assigned_to_me"]
    full_name = db.execute("SELECT p.name FROM applications a JOIN applicants p USING (applicant_id) "
                           "WHERE a.application_id = ?", (UNASSIGNED,)).fetchone()[0]
    assert summary["applicant"] != full_name  # masked, as in the queue
    # Only queue-level facts: no contact details, profile, submitted form, documents or case notes.
    assert set(summary) == {"application_id", "scheme", "stage", "stage_entered", "open_issues", "top_priority",
                            "status", "applicant", "waiting_for_supervisor", "new_submission", "files_submitted",
                            "assigned_to_me"}
    mobile = db.execute("SELECT p.mobile FROM applications a JOIN applicants p USING (applicant_id) "
                        "WHERE a.application_id = ?", (UNASSIGNED,)).fetchone()[0]
    assert mobile not in repr(summary)


def test_claiming_opens_the_full_case_file_and_logs_it_once(db):
    worker = case_workers(db)[0]
    cases.claim(db, worker, UNASSIGNED)
    file = cases.case_file(db, worker, UNASSIGNED)
    cases.case_file(db, worker, UNASSIGNED)  # a Streamlit rerun opens it again
    assert file["case"]["application"]["application_id"] == UNASSIGNED
    assert audit_events(db, "CASE_FILE_OPENED", worker) == [f"Case file {UNASSIGNED} opened."]
    assert authz.can_open_case_file(db, worker, UNASSIGNED)


def test_another_case_workers_application_is_refused_even_as_a_summary(db):
    first, second = case_workers(db)[:2]
    cases.claim(db, first, UNASSIGNED)
    with pytest.raises(AccessDenied, match="another case worker"):
        cases.case_file(db, second, UNASSIGNED)
    with pytest.raises(AccessDenied, match="another case worker"):
        cases.unassigned_summary(db, second, UNASSIGNED)
    assert not authz.can_open_case_file(db, second, UNASSIGNED)


def test_supervisor_assignment_gives_full_access(db):
    worker = case_workers(db)[0]
    decisions.assign_case(db, supervisor(db), UNASSIGNED, worker)
    assert cases.case_file(db, worker, UNASSIGNED)["owner_id"] == worker


def test_supervisor_reads_any_case_file_and_citizens_none(db):
    assert cases.case_file(db, supervisor(db), UNASSIGNED)
    citizen = db.execute("SELECT user_id FROM users WHERE role = 'CITIZEN' ORDER BY user_id").fetchone()[0]
    with pytest.raises(AccessDenied, match="Only staff"):
        cases.case_file(db, citizen, UNASSIGNED)


def test_unknown_application_is_refused_and_logged_without_a_broken_reference(db):
    worker = case_workers(db)[0]
    with pytest.raises(AccessDenied, match="No such application"):
        cases.case_file(db, worker, "APP999")
    row = db.execute("SELECT application_id, details FROM audit_log WHERE event_type = 'ACCESS_DENIED'").fetchone()
    assert row["application_id"] is None and "APP999" in row["details"]


def test_repeated_refusals_are_logged_once_per_window(db):
    worker = case_workers(db)[0]
    for _ in range(5):
        with pytest.raises(AccessDenied):
            cases.case_file(db, worker, UNASSIGNED)
    assert len(audit_events(db, "ACCESS_DENIED", worker)) == 1


def test_simultaneous_claim_gets_a_friendly_refusal(db, monkeypatch):
    first, second = case_workers(db)[:2]
    cases.claim(db, first, UNASSIGNED)
    monkeypatch.setattr(cases, "assignee", lambda db, application_id: None)  # second worker saw it as free
    with pytest.raises(AccessDenied, match="already has a case worker"):
        cases.claim(db, second, UNASSIGNED)


def test_case_worker_and_citizen_cannot_take_supervisor_actions(db):
    worker = case_workers(db)[0]
    citizen = db.execute("SELECT user_id FROM users WHERE role = 'CITIZEN' ORDER BY user_id").fetchone()[0]
    for user in (worker, citizen):
        with pytest.raises(AccessDenied):
            decisions.assign_case(db, user, UNASSIGNED, worker)
        with pytest.raises(AccessDenied):
            decisions.decide(db, user, 1, "APPROVE", "A reason that is long enough.")
        with pytest.raises(AccessDenied):
            decisions.pending_reviews(db, user)
    assert cases.assignee(db, UNASSIGNED) is None


def test_case_worker_cannot_write_to_an_unassigned_case(db):
    worker = case_workers(db)[0]
    with pytest.raises(AccessDenied):
        cases.add_note(db, worker, UNASSIGNED, "A note that is long enough to be accepted.")


def test_submitted_portal_application_is_masked_until_taken(db):
    app = submitted_application(db)
    worker = case_workers(db)[0]
    with pytest.raises(AccessDenied):
        cases.case_file(db, worker, app["application_id"])
    summary = cases.unassigned_summary(db, worker, app["application_id"])
    assert summary["new_submission"] and summary["files_submitted"] == 3
    assert "Priya Test" not in repr(summary)
    cases.claim(db, worker, app["application_id"])
    file = cases.case_file(db, worker, app["application_id"])
    assert file["submitted"] is not None and len(file["files"]) == 3


def test_audit_failure_never_turns_a_refusal_into_an_allow(db, monkeypatch):
    worker = case_workers(db)[0]
    from src import audit

    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("disk I/O error")
    monkeypatch.setattr(audit, "record", broken)
    with pytest.raises(AccessDenied):
        cases.case_file(db, worker, UNASSIGNED)


def test_invalid_input_is_still_reported_for_supervisor_assignment(db):
    with pytest.raises(InvalidInput):
        decisions.assign_case(db, supervisor(db), UNASSIGNED, supervisor(db))
