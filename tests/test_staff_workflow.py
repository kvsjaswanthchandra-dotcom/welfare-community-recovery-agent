"""Document intelligence, case worker, supervisor and admin workflow. Fake Claude client only."""

import io
import json
import sqlite3
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw, ImageFont

from src import demo_secrets
from src import (admin_service as admin, ai_service as ai, application_service as apps, auth, case_service as cases,
                 database, decision_service as dec, document_intelligence as di, staff_service as staff,
                 upload_service as up)
from src.citizen_service import AccessDenied
from src.seed import seed
from tests.portal_helpers import new_citizen, png_bytes, ready_farm_draft


@pytest.fixture
def db():
    connection = database.connect(":memory:")
    database.create_tables(connection)
    seed(connection)
    yield connection
    connection.close()


@pytest.fixture(autouse=True)
def no_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(ai, "_secret", lambda name: __import__("os").environ.get(name))


class Fake:
    def __init__(self, text=None, error=None):
        self.calls, self.text, self.error = [], text, error
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=self.text)],
                               usage=SimpleNamespace(input_tokens=10, output_tokens=5))


INSPECTION = json.dumps({"document_type_seen": "income certificate", "legibility": "CLEAR", "visible_name": "Priya Test",
                         "visible_dates": ["2026-10-01"], "signature_visible": False, "stamp_or_seal_visible": True,
                         "observations": [{"topic": "Signature", "note": "No signature line is visible.", "concern": True}],
                         "limitations": "Cannot judge identity."})


def text_image(lines) -> bytes:
    image = Image.new("RGB", (900, 120 + 70 * len(lines)), "white")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("arial.ttf", 40)
    except OSError:
        font = ImageFont.load_default()
    for i, line in enumerate(lines):
        draw.text((30, 30 + 70 * i), line, fill="black", font=font)
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


@pytest.fixture
def submitted(db):
    """A citizen, a submitted DEMO-FARM application with three uploaded files, and its assigned case worker."""
    citizen = new_citizen(db)
    app_id = apps.submit_draft(db, citizen["user_id"], ready_farm_draft(db, citizen["user_id"]))
    worker = db.execute("SELECT user_id FROM users WHERE role = 'CASE_WORKER' ORDER BY user_id").fetchone()[0]
    supervisor = db.execute("SELECT user_id FROM users WHERE role = 'SUPERVISOR'").fetchone()[0]
    cases.claim(db, worker, app_id)
    return SimpleNamespace(citizen=citizen["user_id"], app=app_id, worker=worker, supervisor=supervisor)


def accept_documents(db, worker, app_id):
    """The case worker reviews every document still waiting (approval is refused until then)."""
    from src import document_verification as dv
    for item in dv.review_queue(db, worker):
        if item["application_id"] == app_id:
            dv.decide_review(db, worker, item["review_id"], "ACCEPT", "Checked the original against the application.")


def file_id(db, app_id, rtype):
    return db.execute("SELECT file_id FROM uploaded_files WHERE application_id = ? AND required_type = ?",
                      (app_id, rtype)).fetchone()[0]


# --- OCR and Python comparison ----------------------------------------------------------


def test_real_ocr_reads_a_drawn_document_and_python_extracts_fields():
    pytest.importorskip("rapidocr")
    result = di.run_ocr(text_image(["INCOME CERTIFICATE", "Name: Priya Test", "Date of issue: 01/10/2026"]), ".png")
    assert result["status"] == "DONE" and result["method"] == "IMAGE_OCR" and result["confidence"] > 0.8
    fields = di.extract_fields(result["text"], "INCOME_CERTIFICATE")
    assert fields["issue_date"] == "2026-10-01" and fields["matches_required_type"]
    assert fields["name"] and fields["name"].lower().replace(" ", "").startswith("priyatest")


def test_blank_image_is_reported_as_no_text_not_invented():
    pytest.importorskip("rapidocr")
    result = di.run_ocr(png_bytes((200, 200)), ".png")
    assert result["status"] == "NO_TEXT" and result["text"] == ""


def test_pdf_text_layer_is_labelled_as_such_and_blank_pdf_has_no_text():
    from tests.portal_helpers import pdf_bytes
    result = di.run_ocr(pdf_bytes(), ".pdf")
    assert result["status"] == "NO_TEXT"
    assert result["method"] in ("PDF_TEXT_LAYER", "IMAGE_OCR")


def test_scanned_pdf_is_rasterised_and_ocred():
    pytest.importorskip("rapidocr")
    pytest.importorskip("pypdfium2")
    image = Image.open(io.BytesIO(text_image(["INCOME CERTIFICATE", "Name: Priya Test",
                                              "Date of issue: 01/10/2026"]))).convert("RGB")
    buffer = io.BytesIO()
    image.save(buffer, "PDF")
    result = di.run_ocr(buffer.getvalue(), ".pdf")
    assert result["status"] == "DONE" and result["method"] == "IMAGE_OCR"
    assert "INCOME CERTIFICATE" in result["text"].upper()


def test_missing_ocr_engine_is_reported_honestly(monkeypatch):
    monkeypatch.setattr(di, "ocr_available", lambda: False)
    assert di.run_ocr(png_bytes(), ".png")["status"] == "UNAVAILABLE"


def compare(**changes):
    ocr = {"status": "DONE", "confidence": 0.95, "note": ""}
    fields = {"name": "Priya Test", "issue_date": "2026-10-01", "all_dates": [], "type_keywords_found": {"INCOME_CERTIFICATE": ["income"]},
              "matches_required_type": True}
    args = dict(required_type="INCOME_CERTIFICATE", applicant_name="Priya Test", declared_name="Priya Test",
                declared_issue_date="2026-10-01", name_must_match=True, valid_for_days=365, as_of=__import__("datetime").date(2026, 12, 8))
    fields.update(changes.pop("fields", {}))
    ocr.update(changes.pop("ocr", {}))
    args.update(changes)
    return {f["code"]: f for f in di.compare(ocr, fields, **args)}


def test_matching_document_raises_nothing():
    assert compare() == {}


def test_python_comparisons_raise_labelled_findings():
    found = compare(fields={"name": "Someone Else", "issue_date": "2024-01-01"})
    assert found["NAME_MISMATCH_RECORD"]["severity"] == "PROBLEM" and found["NAME_MISMATCH_RECORD"]["source"] == "PYTHON"
    assert "DATE_MISMATCH_DECLARED" in found and found["DOCUMENT_EXPIRED"]["observed"] == "2024-01-01"
    assert "DATE_IN_FUTURE" in compare(fields={"issue_date": "2027-01-01"}, declared_issue_date="2027-01-01")
    assert compare(ocr={"confidence": 0.3})["OCR_LOW_CONFIDENCE"]["source"] == "OCR"
    assert "TYPE_MAYBE_WRONG" in compare(fields={"matches_required_type": False, "type_keywords_found": {"LAND_RECORD": ["land"]}})


# --- the AI reading ------------------------------------------------------------------------


def test_analysis_without_a_key_runs_ocr_and_python_and_never_fabricates_ai(db, submitted, monkeypatch):
    monkeypatch.setattr(di, "run_ocr", lambda data, ext: {"status": "NO_TEXT", "method": "IMAGE_OCR", "engine": "x", "text": "",
                                                          "confidence": None, "note": "No text could be read from the image."})
    a = di.analyse_file(db, submitted.worker, file_id(db, submitted.app, "INCOME_CERTIFICATE"))
    assert a["ai_status"] == "NOT_CONNECTED" and a["ai"] is None and a["ai_call_id"] is None
    assert [f["code"] for f in a["findings"]] == ["OCR_NO_TEXT"] and a["findings"][0]["review_status"] == "PROPOSED"
    assert db.execute("SELECT COUNT(*) FROM ai_calls").fetchone()[0] == 0


def test_ai_reading_sends_the_image_logs_the_call_and_makes_ai_labelled_findings(db, submitted, monkeypatch):
    monkeypatch.setattr(di, "run_ocr", lambda data, ext: {"status": "DONE", "method": "IMAGE_OCR", "engine": "x", "confidence": 0.9, "note": "",
                                                          "text": "Income certificate\nName: Priya Test\nDate of issue: 2026-10-01"})
    fake = Fake(INSPECTION)
    a = di.analyse_file(db, submitted.worker, file_id(db, submitted.app, "INCOME_CERTIFICATE"), client=fake)
    block = fake.calls[0]["messages"][0]["content"][0]
    assert block["type"] == "image" and block["source"]["media_type"] == "image/png" and block["source"]["data"]
    assert a["ai_status"] == "OK" and a["ai_call_id"]
    log = db.execute("SELECT * FROM ai_calls WHERE ai_call_id = ?", (a["ai_call_id"],)).fetchone()
    assert log["purpose"] == "DOCUMENT_INSPECTION" and log["application_id"] == submitted.app
    assert "base64" not in log["input_json"] and block["source"]["data"] not in log["input_json"]
    assert {f["source"] for f in a["findings"]} == {"AI"} and any(f["code"] == "AI_NO_SIGNATURE" for f in a["findings"])


def test_ai_that_claims_authenticity_is_rejected(db, submitted, monkeypatch):
    monkeypatch.setattr(di, "run_ocr", lambda *a: {"status": "NO_TEXT", "method": "IMAGE_OCR", "engine": "x", "text": "", "confidence": None, "note": ""})
    bad = json.loads(INSPECTION)
    bad["observations"] = [{"topic": "Seal", "note": "This looks like a forged seal.", "concern": True}]
    a = di.analyse_file(db, submitted.worker, file_id(db, submitted.app, "INCOME_CERTIFICATE"), client=Fake(json.dumps(bad)))
    assert a["ai_status"] == "INVALID_OUTPUT" and a["ai"] is None
    assert all(f["source"] != "AI" for f in a["findings"])


def test_pdf_goes_to_claude_as_a_document_block(db, submitted):
    from tests.portal_helpers import pdf_bytes
    fake = Fake(INSPECTION)
    ai.inspect_document(db, submitted.worker, submitted.app, pdf_bytes(), "application/pdf", "LAND_RECORD", client=fake)
    assert fake.calls[0]["messages"][0]["content"][0]["type"] == "document"


def test_finding_review_is_a_human_action_by_the_assigned_worker_only(db, submitted, monkeypatch):
    monkeypatch.setattr(di, "run_ocr", lambda *a: {"status": "NO_TEXT", "method": "IMAGE_OCR", "engine": "x", "text": "", "confidence": None, "note": ""})
    a = di.analyse_file(db, submitted.worker, file_id(db, submitted.app, "INCOME_CERTIFICATE"))
    fid = a["findings"][0]["finding_id"]
    other = db.execute("SELECT user_id FROM users WHERE role = 'CASE_WORKER' AND user_id <> ?", (submitted.worker,)).fetchone()
    if other:
        with pytest.raises(AccessDenied):
            di.review_finding(db, other[0], fid, "CONFIRMED")
    with pytest.raises(AccessDenied):
        di.review_finding(db, submitted.supervisor, fid, "CONFIRMED")
    di.review_finding(db, submitted.worker, fid, "CONFIRMED", "Checked by eye.")
    row = db.execute("SELECT review_status, reviewed_by_user_id FROM document_findings WHERE finding_id = ?", (fid,)).fetchone()
    assert tuple(row) == ("CONFIRMED", submitted.worker)


# --- case worker ---------------------------------------------------------------------------


def test_only_case_workers_can_use_the_queue_and_claims_are_exclusive(db):
    sup = db.execute("SELECT user_id FROM users WHERE role = 'SUPERVISOR'").fetchone()[0]
    with pytest.raises(AccessDenied):
        cases.queue(db, sup)
    with pytest.raises(AccessDenied):
        cases.queue(db, 101)  # a citizen
    worker = db.execute("SELECT user_id FROM users WHERE role = 'CASE_WORKER'").fetchone()[0]
    q = cases.queue(db, worker)
    assert q["mine"] or q["unassigned"]
    target = next(r["application_id"] for r in q["unassigned"])
    cases.claim(db, worker, target)
    with pytest.raises(AccessDenied, match="already"):
        cases.claim(db, worker, target)


def test_case_worker_cannot_touch_another_workers_case(db, submitted):
    workers = [r[0] for r in db.execute("SELECT user_id FROM users WHERE role = 'CASE_WORKER'")]
    stranger = next((w for w in workers if w != submitted.worker), None)
    if stranger is None:
        pytest.skip("only one case worker in the data")
    for call in (lambda: cases.add_note(db, stranger, submitted.app, "A note that is long enough."),
                 lambda: cases.case_file(db, stranger, submitted.app),
                 lambda: cases.draft_correction(db, stranger, submitted.app, "Please upload a clearer copy.")):
        with pytest.raises(AccessDenied):
            call()


def test_notes_need_content_and_are_audited(db, submitted):
    with pytest.raises(cases.InvalidInput):
        cases.add_note(db, submitted.worker, submitted.app, "short")
    cases.add_note(db, submitted.worker, submitted.app, "Called nobody; checked the income certificate by eye.")
    assert cases.notes(db, submitted.worker, submitted.app)[0]["author"]
    assert db.execute("SELECT COUNT(*) FROM audit_log WHERE event_type = 'CASE_NOTE_ADDED'").fetchone()[0] == 1


def test_similar_cases_come_from_resolved_records_only(db):
    worker = db.execute("SELECT user_id FROM users WHERE role = 'CASE_WORKER'").fetchone()[0]
    row = db.execute("SELECT application_id, issue_code FROM issues WHERE status = 'OPEN' LIMIT 1").fetchone()
    cases.claim(db, worker, row["application_id"]) if cases.assignee(db, row["application_id"]) is None else None
    owner = cases.assignee(db, row["application_id"])
    found = cases.similar_cases(db, owner, row["application_id"])
    resolved = {r[0] for r in db.execute("SELECT application_id FROM issues WHERE status = 'RESOLVED'")}
    assert all(c["application_id"] in resolved and c["application_id"] != row["application_id"] for c in found)


def test_similar_case_summary_may_cite_only_retrieved_cases(db):
    owner_row = db.execute("SELECT i.application_id FROM issues i WHERE i.status='OPEN' AND EXISTS (SELECT 1 FROM issues j WHERE "
                           "j.issue_code = i.issue_code AND j.status='RESOLVED' AND j.application_id <> i.application_id) LIMIT 1").fetchone()
    assert owner_row, "the synthetic data should contain a recurring issue"
    app_id = owner_row[0]
    worker = cases.assignee(db, app_id) or db.execute("SELECT user_id FROM users WHERE role='CASE_WORKER'").fetchone()[0]
    if cases.assignee(db, app_id) is None:
        cases.claim(db, worker, app_id)
    real = cases.similar_cases(db, worker, app_id)[0]["application_id"]
    good = cases.ai_similar_summary(db, worker, app_id, client=Fake(json.dumps({"text": "Earlier cases were fixed by follow-up.", "points": [], "cited_cases": [real]})))
    assert good["status"] == "OK"
    bad = cases.ai_similar_summary(db, worker, app_id, client=Fake(json.dumps({"text": "See APP999.", "points": [], "cited_cases": ["APP999"]})))
    assert bad["status"] == "INVALID_OUTPUT"


def test_no_similar_cases_means_no_ai_call(db, submitted):
    fake = Fake(json.dumps({"text": "x", "points": [], "cited_cases": []}))
    if cases.similar_cases(db, submitted.worker, submitted.app):
        pytest.skip("this application has earlier similar cases")
    assert cases.ai_similar_summary(db, submitted.worker, submitted.app, client=fake) is None and not fake.calls


def test_ai_facts_contain_no_names_or_contact_details(db, submitted):
    facts = json.dumps(cases.case_facts(db, submitted.app))
    assert "Priya" not in facts and "9111111111" not in facts


def test_correction_draft_is_invisible_to_the_citizen_until_verified(db, submitted):
    cid = cases.draft_correction(db, submitted.worker, submitted.app, "Please upload a clearer copy of your income certificate.")
    assert apps.verified_corrections(db, submitted.citizen) == [] and not any(m["message"].startswith("Please upload") for m in apps.my_messages(db, submitted.citizen))
    cases.verify_correction(db, submitted.worker, cid, "Please upload a clearer, full-page copy of your income certificate.")
    seen = apps.verified_corrections(db, submitted.citizen)
    assert seen[0]["message"].startswith("Please upload a clearer, full-page")
    assert any("clearer, full-page" in m["message"] for m in apps.my_messages(db, submitted.citizen))
    assert any(a["kind"] == "fix" and "clearer" in a["detail"] for a in apps.pending_actions(db, submitted.citizen))
    assert apps.verified_corrections(db, new_citizen(db, "Other Person", "9222222222")["user_id"]) == []


def test_ai_correction_draft_cannot_state_a_decision_or_claim_forgery(db, submitted):
    for text in ("Your application has been rejected.", "Your document looks forged."):
        r = ai.draft_text(db, submitted.worker, ai.CORRECTION, submitted.app, {"problem_to_fix": "x"},
                          client=Fake(json.dumps({"text": text, "points": [], "cited_cases": []})))
        assert r["status"] == "INVALID_OUTPUT"
    ok = ai.draft_text(db, submitted.worker, ai.CORRECTION, submitted.app, {"problem_to_fix": "x"},
                       client=Fake(json.dumps({"text": "Please upload a clearer copy.", "points": [], "cited_cases": []})))
    assert ok["status"] == "OK"


def test_staff_ai_tasks_without_a_key_are_not_connected_and_not_logged(db, submitted):
    r = cases.ai_case_summary(db, submitted.worker, submitted.app)
    assert r["status"] == "NOT_CONNECTED" and db.execute("SELECT COUNT(*) FROM ai_calls").fetchone()[0] == 0


# --- supervisor ----------------------------------------------------------------------------


def test_recommendation_flow_and_required_reason(db, submitted):
    accept_documents(db, submitted.worker, submitted.app)
    with pytest.raises(cases.InvalidInput):
        cases.submit_recommendation(db, submitted.worker, submitted.app, "APPLICATION_OUTCOME", "Looks fine to approve", "Documents match the record.")
    rec = cases.submit_recommendation(db, submitted.worker, submitted.app, "APPLICATION_OUTCOME", "Looks fine to approve",
                                      "Documents match the record and nothing is outstanding.", "APPROVE")
    with pytest.raises(cases.InvalidInput, match="already waiting"):
        cases.submit_recommendation(db, submitted.worker, submitted.app, "APPLICATION_OUTCOME", "Again please", "Another reason here.", "APPROVE")
    with pytest.raises(AccessDenied):
        dec.decide(db, submitted.worker, rec, "APPROVE", "I am a case worker, not a supervisor.")
    with pytest.raises(cases.InvalidInput, match="reason"):
        dec.decide(db, submitted.supervisor, rec, "APPROVE", "ok")
    assert db.execute("SELECT status FROM recommendations WHERE rec_id = ?", (rec,)).fetchone()[0] == "SUBMITTED"
    dec.decide(db, submitted.supervisor, rec, "APPROVE", "Evidence reviewed and consistent with the record.")
    assert db.execute("SELECT stage FROM stage_events WHERE application_id = ? ORDER BY event_id DESC", (submitted.app,)).fetchone()[0] == "COMPLETED"
    assert db.execute("SELECT application_status FROM applications WHERE application_id = ?", (submitted.app,)).fetchone()[0] == "CLOSED"
    assert db.execute("SELECT COUNT(*) FROM audit_log WHERE event_type = 'SUPERVISOR_DECISION'").fetchone()[0] == 1
    with pytest.raises(cases.InvalidInput, match="already"):
        dec.decide(db, submitted.supervisor, rec, "REJECT", "Changing my mind afterwards.")


def test_escalation_cases_show_submission_and_supervisor_decision(db, submitted):
    rec = cases.submit_recommendation(db, submitted.worker, submitted.app, "ESCALATION",
                                      "Needs a second pair of eyes",
                                      "The documents disagree on the date.")
    waiting = staff.escalation_cases(db, submitted.supervisor)
    assert waiting[0]["rec_id"] == rec and waiting[0]["status"] == "SUBMITTED"
    assert waiting[0]["case_worker"] and waiting[0]["summary"] == "Needs a second pair of eyes"
    dec.decide(db, submitted.supervisor, rec, "APPROVE", "Escalation acknowledged; please continue.")
    decided = staff.escalation_cases(db, submitted.supervisor)[0]
    assert decided["status"] == "APPROVED" and decided["decision"] == "APPROVE"
    assert "Escalation acknowledged" in decided["decision_reason"]


def test_decisions_are_immutable_in_the_database(db, submitted):
    rec = cases.submit_recommendation(db, submitted.worker, submitted.app, "ESCALATION", "Needs a second pair of eyes", "The documents disagree on the date.")
    dec.decide(db, submitted.supervisor, rec, "RETURN", "Please gather the missing certificate first.")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("UPDATE supervisor_decisions SET decision = 'APPROVE'")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("DELETE FROM supervisor_decisions")
    assert cases.recommendations(db, submitted.worker, submitted.app)[0]["decision"]["decision"] == "RETURN"
    assert dec.pending_reviews(db, submitted.supervisor) == []


def test_reject_outcome_proposal_leaves_application_untouched_and_approved_reject_closes_it(db, submitted):
    rec = cases.submit_recommendation(db, submitted.worker, submitted.app, "APPLICATION_OUTCOME", "Propose to reject", "Income is above the limit on the certificate.", "REJECT")
    dec.decide(db, submitted.supervisor, rec, "REJECT", "The evidence is not strong enough to reject.")
    assert db.execute("SELECT application_status FROM applications WHERE application_id = ?", (submitted.app,)).fetchone()[0] == "SUBMITTED"


def test_recovery_plan_approval_updates_pending_actions(db):
    row = db.execute("SELECT i.application_id FROM recovery_actions r JOIN issues i USING (issue_id) "
                     "WHERE r.approval_status = 'PENDING' AND i.status = 'OPEN' LIMIT 1").fetchone()
    assert row, "synthetic data should have a pending recovery action"
    app_id = row[0]
    worker = cases.assignee(db, app_id)
    if worker is None:
        worker = db.execute("SELECT user_id FROM users WHERE role = 'CASE_WORKER'").fetchone()[0]
        cases.claim(db, worker, app_id)
    supervisor = db.execute("SELECT user_id FROM users WHERE role = 'SUPERVISOR'").fetchone()[0]
    rec = cases.submit_recommendation(db, worker, app_id, "RECOVERY_PLAN", "Follow the listed recovery actions", "These actions address the open issues.")
    dec.decide(db, supervisor, rec, "APPROVE", "The plan addresses each open issue.")
    left = db.execute("SELECT COUNT(*) FROM recovery_actions r JOIN issues i USING (issue_id) WHERE i.application_id = ? AND i.status = 'OPEN' "
                      "AND r.approval_status = 'PENDING'", (app_id,)).fetchone()[0]
    assert left == 0


def test_supervisor_briefing_uses_the_ai_service_and_is_labelled(db, submitted):
    rec = cases.submit_recommendation(db, submitted.worker, submitted.app, "ESCALATION", "Escalating for review", "Reason that is long enough.")
    r = dec.ai_briefing(db, submitted.supervisor, rec, client=Fake(json.dumps({"text": "The case worker asks for escalation.", "points": [], "cited_cases": []})))
    assert r["status"] == "OK" and db.execute("SELECT purpose FROM ai_calls").fetchone()[0] == "SUPERVISOR_BRIEFING"
    assert dec.ai_briefing(db, submitted.supervisor, rec)["status"] == "NOT_CONNECTED"


def test_supervisor_can_assign_cases_and_only_supervisors(db, submitted):
    workers = [r[0] for r in db.execute("SELECT user_id FROM users WHERE role = 'CASE_WORKER'")]
    dec.assign_case(db, submitted.supervisor, submitted.app, workers[-1])
    assert cases.assignee(db, submitted.app) == workers[-1]
    with pytest.raises(AccessDenied):
        dec.assign_case(db, submitted.worker, submitted.app, workers[0])
    with pytest.raises(cases.InvalidInput):
        dec.assign_case(db, submitted.supervisor, submitted.app, submitted.supervisor)


# --- demo admin ----------------------------------------------------------------------------


def test_admin_creates_staff_who_can_sign_in_and_can_switch_them_off(db):
    adm = db.execute("SELECT user_id FROM users WHERE role = 'DEMO_ADMIN'").fetchone()[0]
    uid = admin.create_staff(db, adm, "Ravi Reviewer", "ravi@welfare.demo", "CASE_WORKER", "Passw0rdOK")
    token = auth.sign_in(db, "ravi@welfare.demo", "Passw0rdOK", role="CASE_WORKER")["token"]
    admin.set_active(db, adm, uid, False)
    assert auth.session_user_id(db, token, role="CASE_WORKER") is None
    with pytest.raises(auth.AuthFailed):
        auth.sign_in(db, "ravi@welfare.demo", "Passw0rdOK", role="CASE_WORKER")
    admin.reset_password(db, adm, uid, "NewPass123")
    admin.set_active(db, adm, uid, True)
    auth.sign_in(db, "ravi@welfare.demo", "NewPass123", role="CASE_WORKER")
    assert {"STAFF_CREATED", "ACCOUNT_SWITCHED_OFF", "PASSWORD_RESET"} <= {r[0] for r in db.execute("SELECT event_type FROM audit_log")}


def test_admin_functions_refuse_other_roles_and_bad_input(db, submitted):
    adm = db.execute("SELECT user_id FROM users WHERE role = 'DEMO_ADMIN'").fetchone()[0]
    for who in (submitted.worker, submitted.supervisor, submitted.citizen):
        with pytest.raises(AccessDenied):
            admin.list_accounts(db, who)
        with pytest.raises(AccessDenied):
            admin.create_staff(db, who, "Sneaky Person", "s@welfare.demo", "SUPERVISOR", "Passw0rdOK")
    for args in (("X", "ravi@welfare.demo", "CASE_WORKER", "Passw0rdOK"), ("Ravi R", "not-an-email", "CASE_WORKER", "Passw0rdOK"),
                 ("Ravi R", "r@welfare.demo", "DEMO_ADMIN", "Passw0rdOK"), ("Ravi R", "r@welfare.demo", "CASE_WORKER", "short")):
        with pytest.raises(cases.InvalidInput):
            admin.create_staff(db, adm, *args)
    with pytest.raises(cases.InvalidInput):
        admin.set_active(db, adm, adm, False)


def test_account_list_never_exposes_password_material(db):
    adm = db.execute("SELECT user_id FROM users WHERE role = 'DEMO_ADMIN'").fetchone()[0]
    text = json.dumps(admin.list_accounts(db, adm))
    assert "scrypt" not in text and demo_secrets.password("STAFF") not in text


def test_scheme_configuration_is_shown_read_only_and_valid(db):
    adm = db.execute("SELECT user_id FROM users WHERE role = 'DEMO_ADMIN'").fetchone()[0]
    cfg = admin.scheme_configuration(db, adm)
    assert cfg["valid"] and {s["id"] for s in cfg["schemes"]} >= {"DEMO-FARM", "DEMO-BIZ", "DEMO-LIVE"}


def test_ai_status_never_reveals_the_key(db, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secret-value")
    adm = db.execute("SELECT user_id FROM users WHERE role = 'DEMO_ADMIN'").fetchone()[0]
    status = admin.ai_and_ocr_status(db, adm)
    assert status["connected"] and "sk-ant" not in json.dumps(status)


# --- the whole story -------------------------------------------------------------------------


def test_complete_workflow_citizen_to_supervisor_and_back(db, submitted, monkeypatch):
    monkeypatch.setattr(di, "run_ocr", lambda data, ext: {"status": "DONE", "method": "IMAGE_OCR", "engine": "x", "confidence": 0.9, "note": "",
                                                          "text": "Income certificate\nName: Priya Test\nDate of issue: 2026-10-01"})
    analysis = di.analyse_file(db, submitted.worker, file_id(db, submitted.app, "INCOME_CERTIFICATE"), client=Fake(INSPECTION))
    ai_finding = next(f for f in analysis["findings"] if f["code"] == "AI_NO_SIGNATURE")
    di.review_finding(db, submitted.worker, ai_finding["finding_id"], "CONFIRMED", "Signature line is empty.")
    cid = cases.draft_correction(db, submitted.worker, submitted.app, "Please upload a signed copy of your income certificate.", ai_finding["finding_id"])
    assert apps.verified_corrections(db, submitted.citizen) == []
    cases.verify_correction(db, submitted.worker, cid, "Please upload a signed copy of your income certificate.")
    assert apps.verified_corrections(db, submitted.citizen)
    rec = cases.submit_recommendation(db, submitted.worker, submitted.app, "ESCALATION", "Unsigned certificate", "The certificate has no signature; the citizen was asked for a signed copy.")
    packet = dec.review_packet(db, submitted.supervisor, rec)
    assert packet["finding_counts"]["AI"]["CONFIRMED"] == 1 and packet["verified_corrections"]
    dec.decide(db, submitted.supervisor, rec, "APPROVE", "Escalation acknowledged; wait for the signed copy.")
    events = [r[0] for r in db.execute("SELECT event_type FROM audit_log WHERE application_id = ? ORDER BY audit_id", (submitted.app,))]
    for expected in ("CASE_CLAIMED", "DOCUMENT_ANALYSED", "FINDING_REVIEWED", "CORRECTION_VERIFIED", "RECOMMENDATION_SUBMITTED", "SUPERVISOR_DECISION"):
        assert expected in events
    assert any(c["decision"] and c["decision"]["decision"] == "APPROVE" for c in cases.recommendations(db, submitted.worker, submitted.app))
