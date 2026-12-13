"""Supervisor escalation tracking: recorded escalations only, with waiting time. Synthetic data only."""

from datetime import datetime

import pytest

from src import case_service as cases, decision_service as decisions, staff_service as svc
from src.citizen_service import AccessDenied
from tests.test_staff_workflow import db, no_key, submitted  # noqa: F401  (fixtures)


def _supervisor(db):
    return db.execute("SELECT user_id FROM users WHERE role = 'SUPERVISOR'").fetchone()[0]


def test_nothing_is_called_escalated_without_a_record(db):
    tracker = svc.escalation_tracker(db, _supervisor(db))
    assert tracker["escalations"] == [] and tracker["counts"]["waiting"] == 0
    # Every open P1 issue shows up as "no escalation", not as escalated.
    p1 = svc.priority_one_cases(db, _supervisor(db))
    assert len(tracker["needs_escalation"]) == len(p1) > 0


def test_escalation_is_tracked_from_sent_to_decided(db, submitted):
    sup = submitted.supervisor
    rec = cases.submit_recommendation(db, submitted.worker, submitted.app, "ESCALATION",
                                      "Income proof conflicts with records", "The two documents disagree on income.")
    tracker = svc.escalation_tracker(db, sup)
    row = next(r for r in tracker["escalations"] if r["rec_id"] == rec)
    assert row["status"] == "SUBMITTED" and row["days_waiting"] == 0 and not row["response_overdue"]
    assert tracker["counts"]["waiting"] == 1
    assert submitted.app not in {p["application_id"] for p in tracker["needs_escalation"]}
    decisions.decide(db, sup, rec, "RETURN", "Please attach the bank statement first.")
    tracker = svc.escalation_tracker(db, sup)
    row = next(r for r in tracker["escalations"] if r["rec_id"] == rec)
    assert row["status"] == "RETURNED" and row["decision"] == "RETURN" and "bank statement" in row["decision_reason"]
    assert tracker["counts"] == {**tracker["counts"], "waiting": 0, "returned": 1}


def test_an_escalation_waiting_too_long_is_flagged():
    sent = "2026-12-01T10:00:00"
    late = svc._escalation_clock(sent, None, now=datetime(2026, 12, 5, 9))
    assert late == {"days_waiting": 3, "response_overdue": True}
    on_time = svc._escalation_clock(sent, None, now=datetime(2026, 12, 3, 9))
    assert on_time["response_overdue"] is False
    decided = svc._escalation_clock(sent, "2026-12-09T10:00:00")
    assert decided == {"days_waiting": 8, "response_overdue": False}  # a decided one is never "waiting too long"


def test_only_a_supervisor_can_see_the_tracker(db):
    for role in ("CASE_WORKER", "CITIZEN", "DEMO_ADMIN"):
        user = db.execute("SELECT user_id FROM users WHERE role = ?", (role,)).fetchone()[0]
        with pytest.raises(AccessDenied):
            svc.escalation_tracker(db, user)
