"""Citizen reply to a verified correction, and the case worker's recorded outcome. Synthetic data only."""

import sqlite3

import pytest

from src import application_service as apps, case_service as cases, correction_service as corr, upload_service as up
from src.case_service import InvalidInput
from src.citizen_service import AccessDenied
from tests.portal_helpers import new_citizen, png_bytes
from tests.test_staff_workflow import db, no_key, submitted, file_id  # noqa: F401  (fixtures)


@pytest.fixture
def verified(db, submitted):
    cid = cases.draft_correction(db, submitted.worker, submitted.app, "Please upload a clearer income certificate.")
    cases.verify_correction(db, submitted.worker, cid, "Please upload a clearer income certificate.")
    submitted.cid = cid
    return submitted


def test_citizen_replies_and_case_worker_accepts(db, verified):
    old = file_id(db, verified.app, "INCOME_CERTIFICATE")
    rid = corr.submit_reply(db, verified.citizen, verified.cid, "INCOME_CERTIFICATE", "new.png", png_bytes(), "Clearer copy")
    assert corr.citizen_replies(db, verified.citizen, verified.app)[0]["status"] == "SUBMITTED"
    assert corr.responses(db, verified.worker, verified.app)[0]["response_id"] == rid
    corr.record_outcome(db, verified.worker, rid, "ACCEPTED", "The new copy is clear and complete.")
    assert corr.citizen_replies(db, verified.citizen, verified.app)[0]["status"] == "ACCEPTED"
    assert db.execute("SELECT status FROM uploaded_files WHERE file_id = ?", (old,)).fetchone()[0] == "REPLACED"
    events = [r[0] for r in db.execute("SELECT event_type FROM audit_log WHERE application_id = ?", (verified.app,))]
    assert "CORRECTION_REPLY_SUBMITTED" in events and "CORRECTION_REPLY_VERIFIED" in events


def test_not_accepted_keeps_old_file_and_allows_another_reply(db, verified):
    old = file_id(db, verified.app, "INCOME_CERTIFICATE")
    rid = corr.submit_reply(db, verified.citizen, verified.cid, "INCOME_CERTIFICATE", "a.png", png_bytes())
    with pytest.raises(InvalidInput):  # one open reply at a time
        corr.submit_reply(db, verified.citizen, verified.cid, "INCOME_CERTIFICATE", "b.png", png_bytes())
    corr.record_outcome(db, verified.worker, rid, "NOT_ACCEPTED", "Still cut off at the bottom.")
    assert db.execute("SELECT status FROM uploaded_files WHERE file_id = ?", (old,)).fetchone()[0] == "UPLOADED"
    corr.submit_reply(db, verified.citizen, verified.cid, "INCOME_CERTIFICATE", "c.png", png_bytes())


def test_draft_message_is_not_open_for_reply(db, submitted):
    cid = cases.draft_correction(db, submitted.worker, submitted.app, "A private draft message here.")
    with pytest.raises(AccessDenied):
        corr.submit_reply(db, submitted.citizen, cid, "INCOME_CERTIFICATE", "x.png", png_bytes())


def test_another_citizen_cannot_reply(db, verified):
    other = new_citizen(db, name="Other Person", login="9222222222")
    with pytest.raises(AccessDenied):
        corr.submit_reply(db, other["user_id"], verified.cid, "INCOME_CERTIFICATE", "x.png", png_bytes())
    assert corr.citizen_replies(db, other["user_id"], verified.app) == []


def test_unsafe_file_is_refused_and_leaves_no_record(db, verified):
    with pytest.raises(up.InvalidUpload):
        corr.submit_reply(db, verified.citizen, verified.cid, "INCOME_CERTIFICATE", "evil.exe", b"MZ")
    assert db.execute("SELECT COUNT(*) FROM correction_responses").fetchone()[0] == 0


def test_only_assigned_case_worker_records_outcome_and_reason_required(db, verified):
    rid = corr.submit_reply(db, verified.citizen, verified.cid, "INCOME_CERTIFICATE", "a.png", png_bytes())
    with pytest.raises(AccessDenied):
        corr.record_outcome(db, verified.citizen, rid, "ACCEPTED", "I accept my own reply.")
    with pytest.raises(AccessDenied):
        corr.record_outcome(db, verified.supervisor, rid, "ACCEPTED", "Supervisors do not verify replies.")
    with pytest.raises(InvalidInput):
        corr.record_outcome(db, verified.worker, rid, "ACCEPTED", "ok")
    with pytest.raises(InvalidInput):
        corr.record_outcome(db, verified.worker, rid, "MAYBE", "Not a valid outcome value.")
    corr.record_outcome(db, verified.worker, rid, "ACCEPTED", "Clear and complete copy received.")
    with pytest.raises(InvalidInput):
        corr.record_outcome(db, verified.worker, rid, "NOT_ACCEPTED", "Changing my mind afterwards.")


def _linked_issue(db, app_id, required_type):
    document_id = db.execute("SELECT document_id FROM documents WHERE application_id = ? AND required_type = ? "
                             "ORDER BY recorded_at DESC, document_id DESC LIMIT 1",
                             (app_id, required_type)).fetchone()[0]
    with db:
        return db.execute("INSERT INTO issues (application_id, document_id, issue_code, field, evidence, priority, "
                          "owner, status, detected_at) VALUES (?, ?, 'DOC_EXPIRED', ?, 'Expired.', 'P2', "
                          "'APPLICANT', 'OPEN', '2026-12-01T18:00:00')",
                          (app_id, document_id, required_type)).lastrowid


def _issue_status(db, issue_id):
    return db.execute("SELECT status, resolved_at FROM issues WHERE issue_id = ?", (issue_id,)).fetchone()


def test_reply_moves_issue_to_awaiting_verification_and_accept_resolves_it(db, verified):
    issue_id = _linked_issue(db, verified.app, "INCOME_CERTIFICATE")
    rid = corr.submit_reply(db, verified.citizen, verified.cid, "INCOME_CERTIFICATE", "new.png", png_bytes())
    assert _issue_status(db, issue_id)["status"] == "AWAITING_VERIFICATION"
    corr.record_outcome(db, verified.worker, rid, "ACCEPTED", "Clear and complete copy received.")
    issue = _issue_status(db, issue_id)
    assert issue["status"] == "RESOLVED" and issue["resolved_at"]
    assert db.execute("SELECT status FROM documents WHERE document_id = (SELECT document_id FROM issues WHERE "
                      "issue_id = ?)", (issue_id,)).fetchone()[0] == "REPLACED"
    events = [r[0] for r in db.execute("SELECT event_type FROM audit_log WHERE application_id = ?",
                                       (verified.app,))]
    assert "ISSUE_AWAITING_VERIFICATION" in events and "ISSUE_RESOLVED" in events


def test_not_accepted_reopens_the_issue(db, verified):
    issue_id = _linked_issue(db, verified.app, "INCOME_CERTIFICATE")
    rid = corr.submit_reply(db, verified.citizen, verified.cid, "INCOME_CERTIFICATE", "a.png", png_bytes())
    assert _issue_status(db, issue_id)["status"] == "AWAITING_VERIFICATION"
    corr.record_outcome(db, verified.worker, rid, "NOT_ACCEPTED", "Still cut off at the bottom.")
    assert _issue_status(db, issue_id)["status"] == "OPEN"
    assert _issue_status(db, issue_id)["resolved_at"] is None
    events = [r[0] for r in db.execute("SELECT event_type FROM audit_log WHERE application_id = ?",
                                       (verified.app,))]
    assert "ISSUE_REOPENED" in events
