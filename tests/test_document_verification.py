"""Immediate document scanning, the three outcomes, and the case worker's review. Synthetic data only."""

import json
from types import SimpleNamespace

import pytest

from src import application_service as apps, case_service as cases, citizen_documents as cd
from src import correction_service as corr, decision_service as dec, document_verification as dv
from src.case_service import InvalidInput
from src.citizen_service import AccessDenied
from tests import doc_samples as samples
from tests.portal_helpers import FARM_FORM, new_citizen, png_bytes, ready_farm_draft
from tests.test_staff_workflow import db, no_key  # noqa: F401  (fixtures)


@pytest.fixture
def farm(db):
    citizen = new_citizen(db)["user_id"]
    draft_id = ready_farm_draft(db, citizen, upload=False)
    return SimpleNamespace(citizen=citizen, draft=draft_id)


def upload(db, farm, rtype, data, name="doc.pdf", **kwargs):
    return dv.upload_and_scan(db, farm.citizen, farm.draft, rtype, name, data, use_ai=False, **kwargs)


def codes(result):
    return {r["code"] for r in result["review"]["reasons"]}


# --- configuration ------------------------------------------------------------------------------


def test_requirements_come_from_each_scheme_configuration():
    from src.schemes import get_scheme
    farm = get_scheme("DEMO-FARM").required_documents["LAND_RECORD"]
    assert {a.kind for a in farm.accepted_documents} == {"LAND_RECORD_EXTRACT", "RECORD_OF_RIGHTS",
                                                         "PATTADAR_PASSBOOK", "ADANGAL_PAHANI", "LEASE_AGREEMENT"}
    assert dv.allowed_kinds(farm, "OWNED") == ["LAND_RECORD_EXTRACT", "RECORD_OF_RIGHTS", "PATTADAR_PASSBOOK", "ADANGAL_PAHANI"]
    assert "LEASE_AGREEMENT" in dv.allowed_kinds(farm, "LEASED")
    assert "LAND_RECORD" not in get_scheme("DEMO-BIZ").required_documents  # not the same list for every scheme


# --- A. checks passed ---------------------------------------------------------------------------


def test_correct_land_record_passes_with_extracted_details(db, farm):
    result = upload(db, farm, "LAND_RECORD", samples.land_record())
    review = result["review"]
    assert result["saved"] and review["status"] == "CHECKS_PASSED" and review["reasons"] == []
    assert review["detected_kind"] == "PATTADAR_PASSBOOK"
    assert review["fields"] == {**review["fields"], "holder_name": "Priya Test", "survey_number": "123/4A",
                                "land_extent_acres": 3.0, "issue_date": "2026-06-01"}


def test_identity_document_passes_in_its_own_slot(db, farm):
    assert upload(db, farm, "IDENTITY_PROOF", samples.identity_card())["review"]["status"] == "CHECKS_PASSED"


def test_lease_passes_only_when_leased_land_was_declared(db, farm):
    owned = upload(db, farm, "LAND_RECORD", samples.lease_agreement())
    assert owned["review"]["status"] == "BLOCKED" and "KIND_NOT_ALLOWED" in codes(owned)
    apps.save_draft(db, farm.citizen, farm.draft, {**FARM_FORM, "scheme": {**FARM_FORM["scheme"], "land_tenure": "LEASED"}})
    leased = upload(db, farm, "LAND_RECORD", samples.lease_agreement())
    assert leased["review"]["status"] == "CHECKS_PASSED" and leased["review"]["detected_kind"] == "LEASE_AGREEMENT"
    assert leased["review"]["fields"]["lessor_name"] == "Ravi Owner"


# --- B. definite problems ------------------------------------------------------------------------


def test_wrong_document_is_named_and_blocks_progress(db, farm):
    result = upload(db, farm, "LAND_RECORD", samples.electricity_bill())
    assert result["review"]["status"] == "BLOCKED" and codes(result) == {"WRONG_DOCUMENT"}
    assert "electricity bill" in result["review"]["reasons"][0]["message"]
    gate = dv.draft_gate(db, farm.citizen, farm.draft)
    assert not gate["can_continue"] and "electricity bill" in gate["blocked"][0]


def test_identity_card_uploaded_as_land_evidence_is_wrong(db, farm):
    result = upload(db, farm, "LAND_RECORD", samples.identity_card())
    assert result["review"]["status"] == "BLOCKED" and "WRONG_DOCUMENT" in codes(result)


def test_name_and_acreage_mismatches_are_definite(db, farm):
    result = upload(db, farm, "LAND_RECORD", samples.land_record(name="Ravi Kumar", acres="7.50"))
    assert result["review"]["status"] == "BLOCKED" and {"NAME_MISMATCH", "ACREAGE_MISMATCH"} <= codes(result)
    assert "7.5 acres" in json.dumps(result["review"]["reasons"]) and "3 acres" in json.dumps(result["review"]["reasons"])


def test_missing_extent_is_reported_not_invented(db, farm):
    data = samples.text_pdf(["PATTADAR PASSBOOK (SYNTHETIC)", "Name of Pattadar: Priya Test", "Survey No: 9/1",
                             "Date of issue: 01/06/2026"])
    result = upload(db, farm, "LAND_RECORD", data)
    assert result["review"]["status"] == "BLOCKED" and "EXTENT_MISSING" in codes(result)
    assert result["review"]["fields"]["land_extent_acres"] is None


def test_unreadable_document_is_unable_to_verify_not_invalid(db, farm):
    from tests.portal_helpers import pdf_bytes
    result = upload(db, farm, "LAND_RECORD", pdf_bytes())  # blank page, no text at all
    # Not readable is not invalid: a case worker reads it, and nothing is reported as a mismatch.
    assert result["review"]["status"] == "PENDING_CASE_WORKER_REVIEW" and "UNREADABLE" in codes(result)
    assert {c["result"] for c in result["review"]["fields"]["field_checks"]} == {"UNABLE"}


def test_unsupported_file_is_refused_and_not_stored(db, farm):
    result = upload(db, farm, "LAND_RECORD", b"MZ\x90\x00", name="setup.exe")
    assert not result["saved"] and "cannot be uploaded as evidence" in result["problem"]
    assert db.execute("SELECT COUNT(*) FROM uploaded_files WHERE draft_id = ?", (farm.draft,)).fetchone()[0] == 0


def test_too_old_document_is_a_problem(db, farm):
    result = upload(db, farm, "LAND_RECORD", samples.land_record(date="01/01/2024"))
    assert result["review"]["status"] == "BLOCKED" and "DOCUMENT_TOO_OLD" in codes(result)


# --- C. uncertain --------------------------------------------------------------------------------


def test_partial_name_goes_to_a_case_worker(db, farm):
    result = upload(db, farm, "LAND_RECORD", samples.land_record(name="P. Test"))
    assert result["review"]["status"] == "PENDING_CASE_WORKER_REVIEW" and codes(result) == {"NAME_PARTIAL"}
    gate = dv.draft_gate(db, farm.citizen, farm.draft)
    assert gate["pending"] == ["Land ownership or cultivation evidence"] and not gate["blocked"]


def test_unknown_kind_goes_to_a_case_worker(db, farm):
    data = samples.text_pdf(["SOME PAPER", "Name: Priya Test", "Extent: 3 acres", "Date: 01/06/2026"])
    assert "UNKNOWN_KIND" in codes(upload(db, farm, "LAND_RECORD", data))


def test_low_ocr_confidence_never_becomes_a_definite_rejection(monkeypatch, db, farm):
    from src import document_intelligence as di
    text = "ELECTRICITY BILL\nUnits consumed: 120 kWh\nMeter No: 1"
    monkeypatch.setattr(di, "run_ocr", lambda data, ext: {"status": "DONE", "method": "IMAGE_OCR", "engine": "x",
                                                          "text": text, "confidence": 0.41, "note": ""})
    result = upload(db, farm, "LAND_RECORD", png_bytes(), name="photo.png")
    assert result["review"]["status"] == "PENDING_CASE_WORKER_REVIEW" and {"LOW_CONFIDENCE", "WRONG_DOCUMENT"} <= codes(result)


def test_a_scan_crash_keeps_the_upload_and_the_draft(monkeypatch, db, farm):
    from src import document_intelligence as di
    def boom(*a):
        raise RuntimeError("engine crashed")
    monkeypatch.setattr(di, "run_ocr", boom)
    result = upload(db, farm, "LAND_RECORD", samples.land_record())
    assert result["saved"] and result["review"]["status"] == "PENDING_CASE_WORKER_REVIEW"
    assert apps.get_draft(db, farm.citizen, farm.draft)["form"]["scheme"]["landholding_acres"] == "3"


def test_ai_can_ask_for_a_person_but_never_approve(db, farm):
    def fake(reply):
        return SimpleNamespace(messages=SimpleNamespace(create=lambda **k: SimpleNamespace(
            stop_reason="end_turn", _request_id=None, content=[SimpleNamespace(type="text", text=json.dumps(reply))],
            usage=SimpleNamespace(input_tokens=1, output_tokens=1))))
    base = {"category_assessment": "APPEARS_DIFFERENT", "category_explanation": "Looks different.", "extracted_fields": [],
            "comparisons": [], "missing_information": [], "unclear_text": [], "explanation": "Please check.",
            "suggested_action": "HUMAN_VERIFICATION_RECOMMENDED"}
    worried = dv.upload_and_scan(db, farm.citizen, farm.draft, "LAND_RECORD", "a.pdf", samples.land_record(),
                                 client=fake(base))
    assert worried["review"]["status"] == "PENDING_CASE_WORKER_REVIEW" and "AI_SUGGESTS_CHECK" in codes(worried)
    happy = {**base, "category_assessment": "APPEARS_TO_MATCH", "suggested_action": "NO_ACTION_SUGGESTED"}
    still_bad = dv.upload_and_scan(db, farm.citizen, farm.draft, "LAND_RECORD", "b.pdf", samples.electricity_bill(),
                                   client=fake(happy))
    assert still_bad["review"]["status"] == "BLOCKED"  # AI agreement cannot clear a Python problem


# --- progression and human review ----------------------------------------------------------------


def _submit(db, farm, land=None):
    upload(db, farm, "IDENTITY_PROOF", samples.identity_card())
    upload(db, farm, "INCOME_CERTIFICATE", samples.text_pdf(["INCOME CERTIFICATE (SYNTHETIC)", "Name: Priya Test",
                                                            "Annual income: INR 150000", "Date of issue: 01/10/2026"]))
    upload(db, farm, "LAND_RECORD", land or samples.land_record())
    return apps.submit_draft(db, farm.citizen, farm.draft)


def test_blocked_document_stops_submission_but_keeps_the_draft(db, farm):
    upload(db, farm, "LAND_RECORD", samples.electricity_bill())
    result = apps.validate_draft(db, farm.citizen, farm.draft)
    assert any("electricity bill" in e for e in result["errors"])
    with pytest.raises(apps.InvalidApplication):
        apps.submit_draft(db, farm.citizen, farm.draft)
    assert apps.get_draft(db, farm.citizen, farm.draft)["status"] == "OPEN"


def test_draft_documents_stay_private_until_submitted(db, farm):
    review = upload(db, farm, "LAND_RECORD", samples.land_record(name="P. Test"))["review"]
    worker = db.execute("SELECT user_id FROM users WHERE role = 'CASE_WORKER' ORDER BY user_id").fetchone()[0]
    assert dv.review_queue(db, worker) == []
    with pytest.raises(AccessDenied):
        dv.review_detail(db, worker, review["review_id"])


def test_full_workflow_citizen_scan_case_worker_citizen(db, farm):
    app_id = _submit(db, farm, land=samples.land_record(name="P. Test"))
    citizen_view = {r["required_type"]: r for r in dv.citizen_application_reviews(db, farm.citizen, app_id)}
    assert citizen_view["LAND_RECORD"]["status"] == "PENDING_CASE_WORKER_REVIEW"
    assert citizen_view["IDENTITY_PROOF"]["status"] == "CHECKS_PASSED"
    assert dv.application_document_state(db, app_id)["label"] == "PENDING_CASE_WORKER_REVIEW"

    worker, other = [r[0] for r in db.execute("SELECT user_id FROM users WHERE role = 'CASE_WORKER' ORDER BY user_id")][:2]
    item = next(r for r in dv.review_queue(db, worker) if r["application_id"] == app_id)
    cases.claim(db, worker, app_id)
    with pytest.raises(AccessDenied):  # another worker cannot see or decide it
        dv.review_detail(db, other, item["review_id"])
    detail = dv.review_detail(db, worker, item["review_id"])
    assert detail["data"].startswith(b"%PDF") and "P. Test" in detail["ocr"]["text"] and detail["history"]
    with pytest.raises(InvalidInput):  # a reason is mandatory
        dv.decide_review(db, worker, item["review_id"], "ACCEPT", "ok")
    with pytest.raises(InvalidInput):  # no approval while a document waits
        cases.submit_recommendation(db, worker, app_id, "APPLICATION_OUTCOME", "Approve it", "All fine here.", "APPROVE")
    assert dv.decide_review(db, worker, item["review_id"], "ACCEPT",
                            "Initial P matches Priya; survey and extent agree with the application.") == "ACCEPTED"
    assert db.execute("SELECT d.status FROM documents d JOIN uploaded_files f USING (document_id) WHERE f.file_id = ?",
                      (item["file_id"],)).fetchone()[0] == "VERIFIED"
    events = [r[0] for r in db.execute("SELECT event_type FROM audit_log WHERE application_id = ?", (app_id,))]
    assert "DOCUMENTS_PENDING_CASE_WORKER_REVIEW" in events and "DOCUMENT_REVIEW_DECIDED" in events
    shown = {r["required_type"]: r for r in dv.citizen_application_reviews(db, farm.citizen, app_id)}["LAND_RECORD"]
    assert shown["status"] == "ACCEPTED" and "Initial P" in shown["decision_reason"]
    cases.submit_recommendation(db, worker, app_id, "APPLICATION_OUTCOME", "Approve it", "All documents reviewed.", "APPROVE")


def test_replacement_request_reaches_the_citizen_and_is_resolved(db, farm):
    app_id = _submit(db, farm, land=samples.land_record(name="P. Test"))
    worker = db.execute("SELECT user_id FROM users WHERE role = 'CASE_WORKER' ORDER BY user_id").fetchone()[0]
    cases.claim(db, worker, app_id)
    item = next(r for r in dv.review_queue(db, worker) if r["application_id"] == app_id)
    dv.decide_review(db, worker, item["review_id"], "REQUEST_REPLACEMENT", "Please upload a copy that shows your full name.")
    assert dv.application_document_state(db, app_id)["label"] == "DOCUMENT_PROBLEM"
    message = db.execute("SELECT * FROM correction_requests WHERE application_id = ?", (app_id,)).fetchone()
    assert message["status"] == "VERIFIED" and "full name" in message["final_text"]
    reply = corr.submit_reply(db, farm.citizen, message["correction_id"], "LAND_RECORD", "new.pdf", samples.land_record())
    corr.record_outcome(db, worker, reply, "ACCEPTED", "The new copy shows the full name Priya Test.")
    assert dv.application_document_state(db, app_id) == {"pending": 0, "blocking": 0, "label": "DOCUMENTS_OK"}


def test_only_assigned_case_worker_decides(db, farm):
    app_id = _submit(db, farm, land=samples.land_record(name="P. Test"))
    worker = db.execute("SELECT user_id FROM users WHERE role = 'CASE_WORKER' ORDER BY user_id").fetchone()[0]
    supervisor = db.execute("SELECT user_id FROM users WHERE role = 'SUPERVISOR'").fetchone()[0]
    item = next(r for r in dv.review_queue(db, worker) if r["application_id"] == app_id)
    for user in (worker, supervisor, farm.citizen):  # the worker has not taken the case yet
        with pytest.raises(AccessDenied):
            dv.decide_review(db, user, item["review_id"], "ACCEPT", "Trying to decide without the case.")


def test_unscanned_uploads_are_never_silently_accepted(db):
    citizen = new_citizen(db, login="9222222222")["user_id"]
    draft = ready_farm_draft(db, citizen)  # uploaded without the scan
    app_id = apps.submit_draft(db, citizen, draft)
    assert dv.application_document_state(db, app_id)["pending"] == 3


# --- field-by-field verification shown under each upload -------------------------------------------


def _checks(result):
    return {c["field"]: c for c in result["review"]["fields"]["field_checks"]}


def _identity(name="Priya Test", dob="10/05/1990", issued="01/01/2024"):
    lines = ["DEMO STATE IDENTITY CARD (SYNTHETIC SAMPLE)"] + ([f"Name: {name}"] if name else [])
    lines += ([f"Date of birth: {dob}"] if dob else []) + ["Card holder address: Sample Village 1", f"Date of issue: {issued}"]
    return samples.text_pdf(lines)


def test_matching_identity_card_is_verified_field_by_field(db, farm):
    result = upload(db, farm, "IDENTITY_PROOF", _identity())
    checks = _checks(result)
    assert result["review"]["status"] == "CHECKS_PASSED"
    assert checks["Document type"]["result"] == "MATCH" and checks["Name"]["result"] == "MATCH"
    assert checks["Date of birth"] == {"field": "Date of birth", "on_application": "10/05/1990",
                                       "on_document": "10/05/1990", "result": "MATCH"}
    assert checks["Issue date (validity)"]["result"] == "MATCH"


def test_wrong_date_of_birth_needs_attention_with_a_clear_explanation(db, farm):
    result = upload(db, farm, "IDENTITY_PROOF", _identity(dob="10/05/1989"))
    assert result["review"]["status"] == "BLOCKED" and "DOB_MISMATCH" in codes(result)
    message = next(r["message"] for r in result["review"]["reasons"] if r["code"] == "DOB_MISMATCH")
    assert "does not match the date entered in your application" in message and "10/05/1989" in message
    assert _checks(result)["Date of birth"]["result"] == "MISMATCH"
    assert _checks(result)["Name"]["result"] == "MATCH"
    assert "date_of_birth" in result["review"]["fields"]  # the citizen's profile is never changed by the scan


def test_wrong_name_needs_attention(db, farm):
    result = upload(db, farm, "IDENTITY_PROOF", _identity(name="Ravi Kumar"))
    assert result["review"]["status"] == "BLOCKED" and "NAME_MISMATCH" in codes(result)
    assert _checks(result)["Name"]["result"] == "MISMATCH"


def test_missing_information_is_unable_to_verify_not_a_mismatch(db, farm):
    result = upload(db, farm, "IDENTITY_PROOF", _identity(name=None, dob=None))
    checks = _checks(result)
    assert checks["Name"]["result"] == "UNABLE" and checks["Date of birth"]["result"] == "UNABLE"
    assert checks["Name"]["on_document"] is None and checks["Date of birth"]["on_document"] is None  # nothing invented
    assert result["review"]["status"] != "BLOCKED"


def test_date_of_birth_is_not_taken_as_the_issue_date(db, farm):
    result = upload(db, farm, "IDENTITY_PROOF", samples.text_pdf(
        ["DEMO STATE IDENTITY CARD (SYNTHETIC SAMPLE)", "Name: Priya Test", "Date of birth: 10/05/1990"]))
    assert result["review"]["fields"]["issue_date"] is None


def test_replacing_a_mismatched_document_with_the_correct_one_is_verified(db, farm):
    assert upload(db, farm, "IDENTITY_PROOF", _identity(dob="01/01/1991"))["review"]["status"] == "BLOCKED"
    assert upload(db, farm, "IDENTITY_PROOF", _identity())["review"]["status"] == "CHECKS_PASSED"
    assert dv.draft_gate(db, farm.citizen, farm.draft)["blocked"] == []
