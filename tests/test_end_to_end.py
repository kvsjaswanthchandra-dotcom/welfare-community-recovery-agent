"""The whole journey, stage by stage, with real services, real OCR and no API key. Synthetic data only.

Citizen registers -> profile -> explores schemes -> eligibility -> applies with documents ->
case worker claims -> document analysis -> previous cases -> correction message (draft, then verified) ->
citizen replacement -> rejected, then accepted, with a note -> escalation recommendation ->
supervisor decides -> citizen tracking -> audit log.
"""

import pytest

from src import (ai_service as ai, application_service as apps, auth, case_service as cases,
                 citizen_service as cs, correction_service as corr, decision_service as dec,
                 document_intelligence as di, eligibility, profile_service, staff_service as staff,
                 upload_service as up)
from src.citizen_service import AccessDenied
from tests.portal_helpers import GOOD_PROFILE, FARM_FORM
from tests.test_staff_workflow import accept_documents, db, no_key, text_image  # noqa: F401  (fixtures)


def _form(income_issue="01/04/2026"):
    form = {**FARM_FORM, "documents": {k: dict(v) for k, v in FARM_FORM["documents"].items()}}
    form["documents"]["INCOME_CERTIFICATE"]["issue_date"] = "2026-04-01"  # older than 180 days on 2026-12-08
    return form


def _file(db, app_id, rtype, status="UPLOADED"):
    return db.execute("SELECT file_id FROM uploaded_files WHERE application_id = ? AND required_type = ? "
                      "AND status = ? ORDER BY file_id DESC", (app_id, rtype, status)).fetchone()[0]


def test_full_journey(db):
    pytest.importorskip("rapidocr")
    assert not ai.is_connected(), "this journey must run with no API key"

    # 1. Citizen registers and creates a profile
    account = auth.register_citizen(db, "Priya Test", "9111111111", "Sunrise2026", "Sunrise2026")
    citizen = account["user_id"]
    assert profile_service.get_profile(db, citizen)["complete"] is False
    profile_service.save_profile(db, citizen, GOOD_PROFILE)
    assert profile_service.get_profile(db, citizen)["complete"] is True

    # 2. Scheme exploration and eligibility
    assert any(s["scheme_id"] == "DEMO-FARM" for s in cs.list_schemes())
    assert cs.get_scheme_details("DEMO-FARM")["documents"]
    check = eligibility.run_check(db, citizen, "DEMO-FARM", {})
    assert check["outcome"] and check["check_id"]
    assert eligibility.latest_check(db, citizen, "DEMO-FARM")["check_id"] == check["check_id"]

    # 3. Application with real document images (text drawn, so OCR can read it)
    draft = apps.start_draft(db, citizen, "DEMO-FARM")["draft_id"]
    apps.save_draft(db, citizen, draft, _form())
    pictures = {
        "IDENTITY_PROOF": ["IDENTITY PROOF", "Name: Priya Test", "Date of issue: 01/01/2024"],
        "INCOME_CERTIFICATE": ["INCOME CERTIFICATE", "Name: Priya Test", "Date of issue: 01/04/2026"],
        "LAND_RECORD": ["LAND RECORD", "Name: Priya Test", "Date of issue: 01/01/2026"],
    }
    for rtype, lines in pictures.items():
        up.save_upload(db, citizen, draft, rtype, f"{rtype.lower()}.png", text_image(lines))
    app_id = apps.submit_draft(db, citizen, draft)
    assert db.execute("SELECT application_status FROM applications WHERE application_id = ?",
                      (app_id,)).fetchone()[0] == "SUBMITTED"
    open_codes = {r[0] for r in db.execute("SELECT issue_code FROM issues WHERE application_id = ? "
                                           "AND status = 'OPEN'", (app_id,))}
    assert "DOC_EXPIRED" in open_codes  # the deliberately old income certificate

    # 4. Case worker claims; another worker cannot touch it
    workers = [r[0] for r in db.execute("SELECT user_id FROM users WHERE role = 'CASE_WORKER' ORDER BY user_id")]
    worker, other_worker = workers[0], workers[1]
    supervisor = db.execute("SELECT user_id FROM users WHERE role = 'SUPERVISOR'").fetchone()[0]
    cases.claim(db, worker, app_id)
    assert cases.assignee(db, app_id) == worker
    with pytest.raises(AccessDenied):
        di.analyse_file(db, other_worker, _file(db, app_id, "INCOME_CERTIFICATE"))

    # 5. Document analysis: OCR and Python rules are reported separately; no AI without a key
    income_file = _file(db, app_id, "INCOME_CERTIFICATE")
    analysis = di.analyse_file(db, worker, income_file)
    assert analysis["ocr"]["status"] == "DONE" and analysis["ocr"]["method"] == "IMAGE_OCR"
    assert analysis["ai_status"] == "NOT_CONNECTED" and analysis["ai"] is None
    assert analysis["fields"]["issue_date"] == "2026-04-01"  # read from the pixels, not from what the citizen typed
    sources = {f["source"] for f in analysis["findings"]}
    assert "AI" not in sources
    assert sources, "deterministic checks must report something"
    assert all(f["review_status"] == "PROPOSED" for f in analysis["findings"])  # nothing is confirmed on its own
    expired = [f for f in analysis["findings"] if f["code"] == "DOCUMENT_EXPIRED" and f["source"] == "PYTHON"]
    assert expired, [f["code"] for f in analysis["findings"]]
    di.review_finding(db, worker, expired[0]["finding_id"], "CONFIRMED", "Checked the date by eye.")

    # 6. Previous case comparison is a plain database lookup
    similar = cases.similar_cases(db, worker, app_id)
    assert similar and all(s["application_id"] != app_id for s in similar)

    # 7. Correction message: draft is invisible until verified
    cid = cases.draft_correction(db, worker, app_id, "Please upload an income certificate issued in the last 6 months.",
                                 finding_id=expired[0]["finding_id"])
    assert apps.verified_corrections(db, citizen, app_id) == []
    cases.verify_correction(db, worker, cid, "Please upload an income certificate issued in the last 6 months.")
    seen = apps.verified_corrections(db, citizen, app_id)
    assert len(seen) == 1 and "6 months" in (seen[0].get("final_text") or seen[0].get("text") or str(seen[0]))

    # 8. Replacement 1 is not accepted: the current file stays current
    old_file = income_file
    r1 = corr.submit_reply(db, citizen, cid, "INCOME_CERTIFICATE", "new1.png",
                           text_image(["INCOME CERTIFICATE", "Name: Priya Test", "Date of issue: 01/04/2026"]), "Here")
    corr.record_outcome(db, worker, r1, "NOT_ACCEPTED", "This is still the old certificate date.")
    assert db.execute("SELECT status FROM uploaded_files WHERE file_id = ?", (old_file,)).fetchone()[0] == "UPLOADED"

    # 9. Replacement 2 is accepted: history is preserved
    r2 = corr.submit_reply(db, citizen, cid, "INCOME_CERTIFICATE", "new2.png",
                           text_image(["INCOME CERTIFICATE", "Name: Priya Test", "Date of issue: 01/11/2026"]), "New one")
    corr.record_outcome(db, worker, r2, "ACCEPTED", "New certificate is recent and the name matches.")
    assert db.execute("SELECT status FROM uploaded_files WHERE file_id = ?", (old_file,)).fetchone()[0] == "REPLACED"
    statuses = [r[0] for r in db.execute("SELECT status FROM uploaded_files WHERE application_id = ? AND "
                                         "required_type = 'INCOME_CERTIFICATE' ORDER BY file_id", (app_id,))]
    assert statuses.count("UPLOADED") == 1 and "REPLACED" in statuses  # nothing deleted

    # 10. Escalation recommendation, and the supervisor decides
    accept_documents(db, worker, app_id)  # documents are reviewed before approval can be proposed
    rec = cases.submit_recommendation(db, worker, app_id, "APPLICATION_OUTCOME", "Documents now complete.",
                                      "All three documents are valid after the replacement.", "APPROVE")
    assert [p["rec_id"] for p in dec.pending_reviews(db, supervisor)].count(rec) == 1
    packet = dec.review_packet(db, supervisor, rec)
    assert packet["similar_cases"] and packet["finding_counts"]
    with pytest.raises(AccessDenied):
        dec.decide(db, worker, rec, "APPROVE", "A case worker must not decide this.")
    dec.decide(db, supervisor, rec, "APPROVE", "Evidence reviewed; replacement certificate is valid.")
    assert db.execute("SELECT application_status FROM applications WHERE application_id = ?",
                      (app_id,)).fetchone()[0] != "SUBMITTED"

    # 11. Citizen tracking reflects it
    track = cs.track_application(db, citizen, app_id)
    assert track["application_status"] == db.execute(
        "SELECT application_status FROM applications WHERE application_id = ?", (app_id,)).fetchone()[0]
    assert track["history"]

    # 12. Audit log has every step, in order
    events = [r[0] for r in db.execute("SELECT event_type FROM audit_log WHERE application_id = ? "
                                       "ORDER BY audit_id", (app_id,))]
    for needed in ("CITIZEN_APPLICATION_SUBMITTED", "FINDING_REVIEWED", "CORRECTION_VERIFIED",
                   "CORRECTION_REPLY_SUBMITTED", "CORRECTION_REPLY_VERIFIED", "RECOMMENDATION_SUBMITTED"):
        assert needed in events, (needed, events)
    shown = staff.audit_events(db, supervisor)["rows"]
    assert any(r["application_id"] == app_id for r in shown)

    # 13. Supervisor system status still loads with the new data
    assert staff.system_overview(db, supervisor)  # system status now lives in the Supervisor workspace
    assert staff.system_health(db, supervisor)

    # Integrity
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
