"""Issue lifecycle: Python detects a problem, a case worker verifies the fix. Synthetic data only."""

from datetime import date

import pytest

from src import case_service as cases
from src.case_service import InvalidInput
from src.citizen_service import AccessDenied
from src.dashboard_data import demo_date
from src.issue_service import SYSTEM_RESOLVED_CODES, sync_issues
from tests.test_staff_workflow import db, no_key  # noqa: F401  (fixtures)

TODAY = date.fromisoformat(demo_date())


def _open_issue(db, code: str):
    """An open issue of this code on a case that already has a case worker."""
    for row in db.execute("SELECT * FROM issues WHERE issue_code = ? AND status = 'OPEN' ORDER BY issue_id", (code,)):
        owner = cases.assignee(db, row["application_id"])
        if owner is not None:
            return row, owner
    pytest.skip(f"no assigned open {code} issue in the seed")


def _fix_document(db, issue) -> None:
    """Record a newer, valid document of the same type, as a correction would."""
    old = db.execute("SELECT * FROM documents WHERE document_id = ?", (issue["document_id"],)).fetchone()
    name = db.execute("SELECT p.name FROM applications a JOIN applicants p USING (applicant_id) "
                      "WHERE a.application_id = ?", (issue["application_id"],)).fetchone()[0]
    with db:
        db.execute("INSERT INTO documents (application_id, required_type, actual_type, name_on_document, issue_date, "
                   "status, recorded_at) VALUES (?, ?, ?, ?, ?, 'RECEIVED', ?)",
                   (issue["application_id"], old["required_type"], old["required_type"], name,
                    TODAY.isoformat(), f"{TODAY.isoformat()}T09:00:00"))
        sync_issues(db, issue["application_id"], TODAY)


def _status(db, issue_id: int) -> str:
    return db.execute("SELECT status FROM issues WHERE issue_id = ?", (issue_id,)).fetchone()[0]


def test_a_fixed_document_waits_for_a_human_instead_of_closing_itself(db):
    issue, worker = _open_issue(db, "DOC_EXPIRED")
    _fix_document(db, issue)
    assert _status(db, issue["issue_id"]) == "AWAITING_VERIFICATION"
    events = [r[0] for r in db.execute("SELECT event_type FROM audit_log WHERE application_id = ?",
                                       (issue["application_id"],))]
    assert "ISSUE_AWAITING_VERIFICATION" in events


def test_case_worker_verifies_the_fix_with_a_reason(db):
    issue, worker = _open_issue(db, "DOC_EXPIRED")
    _fix_document(db, issue)
    with pytest.raises(InvalidInput):  # a reason is required
        cases.verify_issue(db, worker, issue["issue_id"], "RESOLVE", "ok")
    assert cases.verify_issue(db, worker, issue["issue_id"], "RESOLVE",
                              "New certificate is current and the name matches.") == "RESOLVED"
    row = db.execute("SELECT status, resolved_at FROM issues WHERE issue_id = ?", (issue["issue_id"],)).fetchone()
    assert row["status"] == "RESOLVED" and row["resolved_at"]
    history = cases.issue_history(db, worker, issue["application_id"])
    assert history[0]["event"] == "ISSUE_VERIFIED_RESOLVED" and "name matches" in history[0]["details"]
    # Running the checks again does not reopen or duplicate a verified issue.
    with db:
        sync_issues(db, issue["application_id"], TODAY)
    assert _status(db, issue["issue_id"]) == "RESOLVED"


def test_resolve_is_refused_while_python_still_finds_the_problem(db):
    issue, worker = _open_issue(db, "DOC_EXPIRED")
    with pytest.raises(InvalidInput, match="still find"):
        cases.verify_issue(db, worker, issue["issue_id"], "RESOLVE", "Looks fine to me, closing it.")
    assert _status(db, issue["issue_id"]) == "OPEN"


def test_reopen_sends_a_weak_fix_back(db):
    issue, worker = _open_issue(db, "DOC_EXPIRED")
    with pytest.raises(InvalidInput):  # only a fix waiting for a check can be reopened
        cases.verify_issue(db, worker, issue["issue_id"], "REOPEN", "Nothing to reopen here yet.")
    _fix_document(db, issue)
    assert cases.verify_issue(db, worker, issue["issue_id"], "REOPEN",
                              "The new copy is unreadable at the bottom.") == "OPEN"


def test_waive_needs_a_reason_and_p1_must_be_escalated(db):
    issue, worker = _open_issue(db, "DOC_NAME_MISMATCH")
    assert cases.verify_issue(db, worker, issue["issue_id"], "WAIVE",
                              "Initials only; the full name matches the identity proof.") == "WAIVED"
    p1, p1_worker = _open_issue(db, "WF_STALL_UNEXPLAINED")
    with pytest.raises(InvalidInput, match="escalation"):
        cases.verify_issue(db, p1_worker, p1["issue_id"], "WAIVE", "This delay does not matter at all.")
    assert _status(db, p1["issue_id"]) == "OPEN"


def test_only_the_assigned_case_worker_can_verify(db):
    issue, worker = _open_issue(db, "DOC_EXPIRED")
    _fix_document(db, issue)
    other = db.execute("SELECT user_id FROM users WHERE role = 'CASE_WORKER' AND user_id <> ? LIMIT 1",
                       (worker,)).fetchone()[0]
    supervisor = db.execute("SELECT user_id FROM users WHERE role = 'SUPERVISOR'").fetchone()[0]
    citizen = db.execute("SELECT user_id FROM users WHERE role = 'CITIZEN' LIMIT 1").fetchone()[0]
    for user in (other, supervisor, citizen):
        with pytest.raises(AccessDenied):
            cases.verify_issue(db, user, issue["issue_id"], "RESOLVE", "Trying to close someone else's issue.")
    assert _status(db, issue["issue_id"]) == "AWAITING_VERIFICATION"


def test_delay_issues_still_clear_when_the_stage_moves_on(db):
    assert SYSTEM_RESOLVED_CODES == {"WF_STAGE_OVERDUE", "WF_STALL_UNEXPLAINED"}
    issue, _ = _open_issue(db, "WF_STAGE_OVERDUE")
    with db:
        db.execute("INSERT INTO stage_events (application_id, event_type, stage, occurred_at) "
                   "VALUES (?, 'STAGE_ENTERED', 'COMPLETED', ?)", (issue["application_id"], f"{TODAY}T10:00:00"))
        sync_issues(db, issue["application_id"], TODAY)
    assert _status(db, issue["issue_id"]) == "RESOLVED"


def test_seeded_history_still_matches_the_dataset_design(db):
    from src.seed import verify
    assert all(verify(db).values())
