"""The AI tasks for all three roles, with a FAKE Claude client (no key, no network). They prove the
wiring, the facts sent, validation, error handling and that AI text never becomes a decision.
Live API behaviour is NOT covered here: it needs a real key."""

import json
from types import SimpleNamespace

import anthropic
import httpx2 as httpx
import pytest

from src import (ai_service as ai, case_service as cases, citizen_ai, decision_service as dec,
                 document_intelligence as di)
from src.case_service import InvalidInput
from src.citizen_service import AccessDenied
from tests.portal_helpers import new_citizen
from tests.test_staff_workflow import Fake, accept_documents, db, no_key, submitted, file_id, text_image  # noqa: F401


def reply(text="Short helpful text.", points=None):
    return json.dumps({"text": text, "points": points or [], "cited_cases": []})


def test_citizen_help_sends_only_own_facts_and_validates(db, submitted):
    fake = Fake(reply("Your income certificate is too old.", ["Upload a newer income certificate."]))
    result = citizen_ai.help_me(db, submitted.citizen, submitted.app, citizen_ai.DOCS, client=fake)
    assert result["status"] == "OK" and result["result"]["points"]
    sent = fake.calls[0]["messages"][0]["content"]
    assert submitted.app in db.execute("SELECT application_id FROM applications WHERE application_id = ?", (submitted.app,)).fetchone()[0]
    assert "problems_to_fix" in sent and "9111111111" not in sent  # no contact details
    assert fake.calls[0]["system"].startswith("You help a citizen")
    progress = citizen_ai.help_me(db, submitted.citizen, submitted.app, citizen_ai.PROGRESS, client=Fake(reply("You are in review.")))
    assert progress["status"] == "OK"


def test_citizen_cannot_ask_about_someone_elses_application(db, submitted):
    other = new_citizen(db, name="Other Person", login="9222222222")
    with pytest.raises(AccessDenied):
        citizen_ai.help_me(db, other["user_id"], submitted.app, citizen_ai.DOCS, client=Fake(reply()))


def test_citizen_text_that_states_a_decision_is_rejected(db, submitted):
    result = citizen_ai.help_me(db, submitted.citizen, submitted.app, citizen_ai.PROGRESS,
                                client=Fake(reply("Good news, your application is approved.")))
    assert result["status"] == ai.INVALID and result["result"] is None


def test_without_a_key_nothing_is_generated(db, submitted):
    for call in (lambda: citizen_ai.help_me(db, submitted.citizen, submitted.app, citizen_ai.DOCS),
                 lambda: cases.ai_history_summary(db, submitted.worker, submitted.app),
                 lambda: cases.ai_escalation_summary(db, submitted.worker, submitted.app)):
        r = call()
        assert r["status"] == "NOT_CONNECTED" and r["result"] is None and r["call_id"] is None


def test_ocr_review_needs_an_analysis_then_sends_text_but_logs_no_ocr_text(db, submitted, monkeypatch):
    pytest.importorskip("rapidocr")
    fid = file_id(db, submitted.app, "INCOME_CERTIFICATE")
    with pytest.raises(InvalidInput):
        cases.ai_ocr_review(db, submitted.worker, submitted.app, fid, client=Fake(reply()))
    monkeypatch.setattr(di, "run_ocr", lambda *a: {"status": "DONE", "method": "IMAGE_OCR", "engine": "x", "confidence": 0.9,
                                                  "note": "", "text": "INCOME CERTIFICATE\nName: Priya Test\nDate of issue: 01/04/2026"})
    di.analyse_file(db, submitted.worker, fid)
    fake = Fake(reply("The date on the document is older than declared.", ["Date differs from the declared issue date."]))
    r = cases.ai_ocr_review(db, submitted.worker, submitted.app, fid, client=fake)
    assert r["status"] == "OK"
    assert "INCOME CERTIFICATE" in fake.calls[0]["messages"][0]["content"]  # the model saw the OCR text
    logged = db.execute("SELECT input_json FROM ai_calls WHERE ai_call_id = ?", (r["call_id"],)).fetchone()[0]
    assert "Priya" not in logged and "ocr_text_characters" in logged  # but the log has no OCR text or names


def test_history_and_escalation_use_recorded_facts_and_need_the_assigned_worker(db, submitted):
    fake = Fake(reply("Case opened, one note, nothing else yet."))
    assert cases.ai_history_summary(db, submitted.worker, submitted.app, client=fake)["status"] == "OK"
    assert cases.ai_escalation_summary(db, submitted.worker, submitted.app, client=Fake(reply("Ask supervisor to review.")))["status"] == "OK"
    other = db.execute("SELECT user_id FROM users WHERE role = 'CASE_WORKER' ORDER BY user_id DESC").fetchone()[0]
    with pytest.raises(AccessDenied):
        cases.ai_history_summary(db, other, submitted.app, client=Fake(reply()))


def test_supervisor_evidence_review_is_supervisor_only_and_decides_nothing(db, submitted):
    accept_documents(db, submitted.worker, submitted.app)
    rec = cases.submit_recommendation(db, submitted.worker, submitted.app, "APPLICATION_OUTCOME", "Docs complete.",
                                      "All documents valid.", "APPROVE")
    fake = Fake(reply("Evidence mostly supports the proposal.", ["Supporting: documents valid.", "To verify: income date."]))
    r = dec.ai_evidence_review(db, submitted.supervisor, rec, client=fake)
    assert r["status"] == "OK" and r["result"]["points"][0].startswith("Supporting")
    with pytest.raises(AccessDenied):
        dec.ai_evidence_review(db, submitted.worker, rec, client=Fake(reply()))
    with pytest.raises(AccessDenied):
        dec.ai_evidence_review(db, submitted.citizen, rec, client=Fake(reply()))
    status = db.execute("SELECT status FROM recommendations WHERE rec_id = ?", (rec,)).fetchone()[0]
    assert status == "SUBMITTED"  # AI changed nothing


@pytest.mark.parametrize("error, expected", [
    (anthropic.AuthenticationError("bad", response=httpx.Response(401, request=httpx.Request("POST", "https://x")), body=None), "rejected the API key"),
    (anthropic.RateLimitError("slow", response=httpx.Response(429, request=httpx.Request("POST", "https://x")), body=None), "busy"),
    (anthropic.APITimeoutError(request=httpx.Request("POST", "https://x")), "too long"),
    (anthropic.APIConnectionError(request=httpx.Request("POST", "https://x")), "Could not reach"),
    (anthropic.NotFoundError("no model", response=httpx.Response(404, request=httpx.Request("POST", "https://x")), body=None), "was not found"),
    (RuntimeError("boom"), "failed unexpectedly"),
])
def test_every_api_failure_becomes_a_message_not_a_crash(db, submitted, error, expected):
    r = cases.ai_history_summary(db, submitted.worker, submitted.app, client=Fake(error=error))
    assert r["status"] == ai.ERROR and expected in r["message"] and r["result"] is None
    assert db.execute("SELECT status FROM ai_calls WHERE ai_call_id = ?", (r["call_id"],)).fetchone()[0] == ai.ERROR


def test_invalid_json_is_not_shown(db, submitted):
    r = cases.ai_history_summary(db, submitted.worker, submitted.app, client=Fake("this is not json"))
    assert r["status"] == ai.INVALID and r["result"] is None


def test_key_is_never_stored_or_logged(db, submitted, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-secret-123")
    r = cases.ai_history_summary(db, submitted.worker, submitted.app, client=Fake(reply()))
    rows = " ".join(str(tuple(x)) for x in db.execute("SELECT * FROM ai_calls"))
    assert "sk-ant-test-secret-123" not in rows and r["status"] == "OK"
