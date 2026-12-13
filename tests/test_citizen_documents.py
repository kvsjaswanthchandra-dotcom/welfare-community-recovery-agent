"""Scheme-specific documents, Python validation, OCR text, AI analysis and isolation.

A fake client stands in for Claude (tests only): no network, no key. OCR text is supplied
by patching run_ocr where a deterministic text is needed.
"""

import json

import pytest

from src import ai_service as ai, application_service as apps, case_service as cases
from src import citizen_documents as cd, database, document_intelligence as di, upload_service as up
from src.citizen_service import AccessDenied
from src.seed import seed
from tests.portal_helpers import new_citizen, png_bytes, ready_farm_draft
from tests.test_ai_service import Fake, error, reply
import anthropic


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


def set_ocr(monkeypatch, text, confidence=0.95, status="DONE"):
    monkeypatch.setattr(di, "run_ocr", lambda data, ext: {
        "status": status, "method": "IMAGE_OCR", "engine": "test", "text": text, "confidence": confidence, "note": ""})


@pytest.fixture
def farm(db):
    citizen = new_citizen(db)
    draft_id = ready_farm_draft(db, citizen["user_id"])
    file_id = lambda t: db.execute("SELECT file_id FROM uploaded_files WHERE draft_id = ? AND required_type = ? AND status = 'UPLOADED'",
                                   (draft_id, t)).fetchone()[0]
    return citizen["user_id"], draft_id, file_id


def by_code(check, code):
    return next(i for i in check["python"] if i["code"] == code)


# --- scheme-specific requirements ---------------------------------------------------------------


def test_each_scheme_lists_only_its_own_documents():
    types = {s: [r["type"] for r in cd.requirements(s)] for s in ("DEMO-FARM", "DEMO-BIZ", "DEMO-LIVE")}
    assert types["DEMO-FARM"] == ["IDENTITY_PROOF", "INCOME_CERTIFICATE", "LAND_RECORD"]
    assert types["DEMO-BIZ"] == ["IDENTITY_PROOF", "INCOME_CERTIFICATE", "BUSINESS_PROOF"]
    assert types["DEMO-LIVE"] == ["IDENTITY_PROOF", "INCOME_CERTIFICATE", "LIVELIHOOD_PROOF"]
    assert all("LAND_RECORD" not in v for k, v in types.items() if k != "DEMO-FARM")


def test_overview_shows_uploaded_and_missing_and_refuses_another_schemes_document(db):
    a = new_citizen(db)
    draft = cd.ensure_draft(db, a["user_id"], "DEMO-BIZ")
    up.save_upload(db, a["user_id"], draft["draft_id"], "IDENTITY_PROOF", "id.png", png_bytes())
    view = cd.overview(db, a["user_id"], draft["draft_id"])
    assert [d["uploaded"] for d in view["documents"]] == [True, False, False] and not view["complete"]
    assert view["missing"] == ["Income proof", "Business activity proof (for example a shop or vending registration)"]
    with pytest.raises(up.InvalidUpload, match="not required"):
        up.save_upload(db, a["user_id"], draft["draft_id"], "LAND_RECORD", "land.png", png_bytes())


def test_replacing_a_file_keeps_one_current_file(db):
    a = new_citizen(db)
    d = cd.ensure_draft(db, a["user_id"], "DEMO-LIVE")["draft_id"]
    first = up.save_upload(db, a["user_id"], d, "IDENTITY_PROOF", "one.png", png_bytes())
    second = up.save_upload(db, a["user_id"], d, "IDENTITY_PROOF", "two.png", png_bytes((50, 40)))
    current = up.current_files(db, a["user_id"], d)["IDENTITY_PROOF"]
    assert current["file_id"] == second["file_id"] != first["file_id"]


def test_privacy_masking_hides_long_numbers_and_pan_but_keeps_dates_and_amounts():
    text = "ID 1234 5678 9012 PAN ABCDE1234F income 150000 date 2026-10-01 area 3 acres account 123456789012"
    masked = cd.mask_sensitive(text)
    assert "1234 5678 9012" not in masked and "ABCDE1234F" not in masked and "123456789012" not in masked
    assert "150000" in masked and "2026-10-01" in masked and "3 acres" in masked


# --- Python validation + OCR ---------------------------------------------------------------------


def test_land_record_area_is_compared_with_the_declared_area(db, farm, monkeypatch):
    uid, _, fid = farm
    set_ocr(monkeypatch, "Land Record\nName: Priya Test\nIssue date: 2026-01-01\nExtent: 3 acres\nSurvey 12")
    ok = cd.check_file(db, uid, fid("LAND_RECORD"), use_ai=False)
    assert by_code(ok, "LAND_AREA")["status"] == cd.PASS and ok["ocr"]["status"] == "DONE"
    set_ocr(monkeypatch, "Land Record\nName: Priya Test\nIssue date: 2026-01-01\nExtent: 8 acres")
    bad = cd.check_file(db, uid, fid("LAND_RECORD"), use_ai=False)
    assert by_code(bad, "LAND_AREA")["status"] == cd.WARN and "declared 3 acres" in by_code(bad, "LAND_AREA")["detail"]


def test_name_mismatch_and_old_document_are_flagged_by_python(db, farm, monkeypatch):
    uid, _, fid = farm
    set_ocr(monkeypatch, "Income certificate\nName: Someone Else\nIssue date: 2024-01-01\nAnnual income Rs 150000")
    check = cd.check_file(db, uid, fid("INCOME_CERTIFICATE"), use_ai=False)
    codes = {i["code"]: i["status"] for i in check["python"]}
    assert codes["NAME_MISMATCH_RECORD"] == cd.FAIL and codes["DOCUMENT_EXPIRED"] == cd.FAIL
    assert codes["INCOME_AMOUNT"] == cd.PASS
    assert check["ai_status"] == "NOT_RUN"


def test_land_checks_do_not_apply_to_other_documents_or_schemes(db, farm, monkeypatch):
    uid, _, fid = farm
    set_ocr(monkeypatch, "Identity card\nName: Priya Test\nIssue date: 2024-01-01 extent 9 acres")
    check = cd.check_file(db, uid, fid("IDENTITY_PROOF"), use_ai=False)
    assert not [i for i in check["python"] if i["code"] == "LAND_AREA"]


def test_unreadable_document_is_handled_gracefully(db, farm, monkeypatch):
    uid, _, fid = farm
    set_ocr(monkeypatch, "", confidence=None, status="NO_TEXT")
    check = cd.check_file(db, uid, fid("IDENTITY_PROOF"), use_ai=False)
    assert check["ocr"]["status"] == "NO_TEXT" and any(i["code"] == "OCR_NO_TEXT" for i in check["python"])


def test_sensitive_numbers_are_not_stored_from_ocr_text(db, farm, monkeypatch):
    uid, _, fid = farm
    set_ocr(monkeypatch, "Name: Priya Test\nID 1234 5678 9012\nIssue date: 2024-01-01")
    check = cd.check_file(db, uid, fid("IDENTITY_PROOF"), use_ai=False)
    assert "1234 5678 9012" not in check["ocr"]["text"]
    stored = db.execute("SELECT ocr_text FROM citizen_document_checks").fetchone()[0]
    assert "9012" not in stored


def test_real_ocr_pipeline_runs_on_a_real_image_without_crashing(db, farm):
    uid, _, fid = farm  # the uploaded files are plain coloured images: OCR must report, not invent, text
    check = cd.check_file(db, uid, fid("IDENTITY_PROOF"), use_ai=False)
    assert check["ocr"]["status"] in ("NO_TEXT", "UNAVAILABLE", "DONE", "FAILED")
    assert check["python"][0]["code"] == "FILE_FORMAT"


# --- AI analysis ---------------------------------------------------------------------------------

GOOD = {"category_assessment": "APPEARS_TO_MATCH", "category_explanation": "It looks like a land record.",
        "extracted_fields": [{"field": "holder", "value": "Priya Test"}],
        "comparisons": [{"field": "area", "declared": "3 acres", "found": "3 acres", "assessment": "CONSISTENT", "note": "Same."}],
        "missing_information": [], "unclear_text": [], "explanation": "The area matches what you declared.",
        "suggested_action": "HUMAN_VERIFICATION_RECOMMENDED"}


def with_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")


def test_ai_not_connected_without_key_makes_no_call(db, farm, monkeypatch):
    uid, _, fid = farm
    set_ocr(monkeypatch, "x")
    check = cd.check_file(db, uid, fid("LAND_RECORD"), use_ai=True)
    assert check["ai_status"] == "NOT_CONNECTED"
    assert db.execute("SELECT COUNT(*) FROM ai_calls").fetchone()[0] == 0


def test_ai_analysis_is_validated_stored_and_sends_the_image_and_text(db, farm, monkeypatch):
    uid, _, fid = farm
    set_ocr(monkeypatch, "Name: Priya Test\nExtent: 3 acres")
    fake = Fake(reply(json.dumps(GOOD)))
    check = cd.check_file(db, uid, fid("LAND_RECORD"), use_ai=True, client=fake)
    assert check["ai_status"] == "OK" and check["ai"]["suggested_action"] == "HUMAN_VERIFICATION_RECOMMENDED"
    sent = fake.calls[0]["messages"][0]["content"]
    assert sent[0]["type"] == "image" and "3 acres" in sent[1]["text"]
    log = db.execute("SELECT input_json FROM ai_calls").fetchone()[0]
    assert "Priya" not in log and "base64" not in log  # neither the name, the text nor the image bytes are logged


@pytest.mark.parametrize("bad", [
    {"explanation": "This land record is genuine."},
    {"explanation": "The citizen is the legal owner of the land."},
    {"explanation": "The application is approved."},
    {"category_explanation": "Looks forged."},
])
def test_ai_claims_about_authenticity_ownership_or_decisions_are_rejected(db, farm, monkeypatch, bad):
    uid, _, fid = farm
    set_ocr(monkeypatch, "x")
    check = cd.check_file(db, uid, fid("LAND_RECORD"), use_ai=True, client=Fake(reply(json.dumps({**GOOD, **bad}))))
    assert check["ai_status"] == "INVALID_OUTPUT" and check["ai"].get("message")


def test_ai_api_failure_is_reported_not_hidden(db, farm, monkeypatch):
    uid, _, fid = farm
    with_key(monkeypatch)
    set_ocr(monkeypatch, "x")
    check = cd.check_file(db, uid, fid("LAND_RECORD"), use_ai=True, client=Fake(error=error(anthropic.AuthenticationError, 401)))
    assert check["ai_status"] == "ERROR" and "rejected the API key" in check["ai"]["message"]
    assert db.execute("SELECT status FROM ai_calls").fetchone()[0] == "ERROR"


def test_connection_status_is_verified_only_after_a_real_successful_call(db, monkeypatch):
    assert not ai.connection_status(db)["configured"] and "ANTHROPIC_API_KEY" in ai.connection_status(db)["how_to_connect"]
    with_key(monkeypatch)
    status = ai.connection_status(db)
    assert status["configured"] and not status["verified"] and "sk-test" not in json.dumps(status)
    ok = ai.test_connection(db, None, client=Fake(reply('{"ok": true}')))
    assert ok["status"] == "OK" and ai.connection_status(db)["verified"]


def test_effort_setting_is_dropped_if_the_model_rejects_it(db, monkeypatch):
    calls = []

    class Picky:
        messages = type("M", (), {})()

    # the real error text must mention the parameter for the retry to apply
    import httpx2 as httpx
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    err = anthropic.BadRequestError("output_config.effort is not supported", response=httpx.Response(400, request=req), body=None)

    def create2(**kw):
        calls.append(kw)
        if "output_config" in kw:
            raise err
        return reply('{"ok": true}')
    Picky.messages.create = staticmethod(create2)
    assert ai.test_connection(db, None, client=Picky())["status"] == "OK" and len(calls) == 2


# --- isolation and staff view ---------------------------------------------------------------------


def test_one_citizen_cannot_check_or_read_another_citizens_file(db, farm, monkeypatch):
    uid, _, fid = farm
    other = new_citizen(db, name="Other Person", login="9222222222")
    set_ocr(monkeypatch, "x")
    f = fid("IDENTITY_PROOF")
    with pytest.raises(AccessDenied):
        cd.check_file(db, other["user_id"], f, use_ai=False)
    with pytest.raises(AccessDenied):
        cd.latest_check(db, other["user_id"], f)
    with pytest.raises(AccessDenied):
        cd.overview(db, other["user_id"], farm[1])


def test_case_worker_sees_the_citizens_check_and_human_status_after_submission(db, monkeypatch):
    citizen = new_citizen(db)
    draft_id = ready_farm_draft(db, citizen["user_id"])
    fid = db.execute("SELECT file_id FROM uploaded_files WHERE draft_id = ? AND required_type = 'LAND_RECORD'", (draft_id,)).fetchone()[0]
    set_ocr(monkeypatch, "Name: Priya Test\nExtent: 3 acres")
    cd.check_file(db, citizen["user_id"], fid, use_ai=False)
    app_id = apps.submit_draft(db, citizen["user_id"], draft_id)
    worker, other = [r[0] for r in db.execute("SELECT user_id FROM users WHERE role = 'CASE_WORKER' ORDER BY user_id LIMIT 2")]
    with pytest.raises(AccessDenied):
        cd.staff_check_for_file(db, worker, fid)  # not assigned yet
    cases.claim(db, worker, app_id)
    seen = cd.staff_check_for_file(db, worker, fid)
    assert seen["required_type"] == "LAND_RECORD" and seen["ocr"]["text"].startswith("Name")
    with pytest.raises(AccessDenied):
        cd.staff_check_for_file(db, citizen["user_id"], fid)  # citizens are not staff
    row = db.execute("SELECT * FROM uploaded_files WHERE file_id = ?", (fid,)).fetchone()
    assert cd.human_status(db, row)["code"] == "AWAITING"
    db.execute("UPDATE documents SET status = 'VERIFIED' WHERE document_id = ?", (row["document_id"],))
    assert cd.human_status(db, row)["code"] == "VERIFIED"


def test_real_ocr_reads_text_from_a_generated_image_and_masks_numbers(db):
    import io
    from PIL import Image, ImageDraw, ImageFont
    if not di.ocr_available():
        pytest.skip("OCR engine not installed")
    image = Image.new("RGB", (900, 330), "white")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("arial.ttf", 40)
    except OSError:
        pytest.skip("no TrueType font for the test image")
    for i, line in enumerate(["Land Record", "Name: Priya Test", "Extent: 3 acres", "ID 1234 5678 9012"]):
        draw.text((30, 20 + 70 * i), line, fill="black", font=font)
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    a = new_citizen(db)
    d = cd.ensure_draft(db, a["user_id"], "DEMO-FARM")["draft_id"]
    saved = up.save_upload(db, a["user_id"], d, "LAND_RECORD", "land.png", buffer.getvalue())
    check = cd.check_file(db, a["user_id"], saved["file_id"], use_ai=False)
    assert check["ocr"]["status"] == "DONE" and "Priya Test" in check["ocr"]["text"]
    assert "9012" not in check["ocr"]["text"] and check["fields"]["matches_required_type"]
    assert by_code(check, "LAND_AREA")["status"] == cd.INFO  # no acres declared yet in this draft
