"""The document check screens, driven through the real app: citizen Step 4, Track Application and
the case worker's Document Reviews page."""

from src import application_service as apps, case_service as cases, database, document_verification as dv
from src.validation import PROJECT_ROOT
from tests import doc_samples as samples
from tests.nav import go, open_new_application, open_app
from tests.portal_helpers import new_citizen, ready_farm_draft

APP_FILE = str(PROJECT_ROOT / "app.py")
INCOME = samples.text_pdf(["INCOME CERTIFICATE (SYNTHETIC)", "Name: Priya Test", "Annual income: INR 150000",
                           "Date of issue: 01/10/2026"])


def page_text(at) -> str:
    return " ".join([m.value for m in at.markdown] + [c.value for c in at.caption] + [x.value for x in at.error]
                    + [x.value for x in at.success] + [x.value for x in at.warning] + [x.value for x in at.info])


def farm_draft(seeded_file, land):
    db = database.connect(seeded_file)
    citizen = new_citizen(db)["user_id"]
    draft_id = ready_farm_draft(db, citizen, upload=False)
    for rtype, data in (("IDENTITY_PROOF", samples.identity_card()), ("INCOME_CERTIFICATE", INCOME), ("LAND_RECORD", land)):
        dv.upload_and_scan(db, citizen, draft_id, rtype, f"{rtype.lower()}.pdf", data, use_ai=False)
    db.close()
    return citizen, draft_id


def open_documents_step(citizen, draft_id):
    at = open_app(APP_FILE, "CITIZEN", 60, citizen)
    at.session_state["citizen_draft"], at.session_state["citizen_step"] = draft_id, 3
    open_new_application(at)
    return at


def continue_button(at, draft_id):
    return at.button(key=f"doc_next_{draft_id}")


def test_wrong_document_shows_the_problem_and_switches_continue_off(seeded_file):
    citizen, draft_id = farm_draft(seeded_file, samples.electricity_bill())
    at = open_documents_step(citizen, draft_id)
    assert not at.exception
    shown = page_text(at)
    assert "Document problem" in shown and "an electricity bill" in shown and "not proof that the document is genuine" in shown
    assert continue_button(at, draft_id).disabled
    db = database.connect(seeded_file)
    assert apps.get_draft(db, citizen, draft_id)["status"] == "OPEN"  # the draft is kept


def test_passed_documents_show_details_and_allow_continue(seeded_file):
    citizen, draft_id = farm_draft(seeded_file, samples.land_record())
    at = open_documents_step(citizen, draft_id)
    shown = page_text(at)
    assert not at.exception and "Checks passed" in shown and "123/4A" in shown and "Pattadar Passbook" in shown
    assert not continue_button(at, draft_id).disabled
    continue_button(at, draft_id).click().run()
    assert at.session_state["citizen_step"] == 4


def test_uncertain_document_says_manual_verification_and_allows_continue(seeded_file):
    citizen, draft_id = farm_draft(seeded_file, samples.land_record(name="P. Test"))
    at = open_documents_step(citizen, draft_id)
    shown = page_text(at)
    assert "Manual verification required" in shown and "only partly matches" in shown
    assert not continue_button(at, draft_id).disabled


def test_case_worker_reviews_on_the_page_and_the_citizen_sees_the_decision(seeded_file):
    citizen, draft_id = farm_draft(seeded_file, samples.land_record(name="P. Test"))
    db = database.connect(seeded_file)
    app_id = apps.submit_draft(db, citizen, draft_id)
    worker = db.execute("SELECT MIN(user_id) FROM users WHERE role = 'CASE_WORKER'").fetchone()[0]
    cases.claim(db, worker, app_id)
    review_id = next(r["review_id"] for r in dv.review_queue(db, worker) if r["application_id"] == app_id)

    at = open_app(APP_FILE, "CASE_WORKER", 60, user_id=worker)
    go(at, "Document Reviews")
    at.selectbox(key="dr_pick").set_value(review_id).run()
    assert not at.exception and "only partly matches" in page_text(at)
    assert any(b.label == "Download the original" for b in at.get("download_button"))
    at.radio[0].set_value("ACCEPT")
    at.text_area[0].input("Checked the passbook: P is Priya, survey and extent agree.")
    next(b for b in at.button if b.label == "Record decision").click().run()
    assert not at.exception
    assert dv.review_for_file(db, dv.review_detail(db, worker, review_id)["file_id"])["status"] == "ACCEPTED"

    citizen_at = open_app(APP_FILE, "CITIZEN", 60, citizen)
    go(citizen_at, "Track Application")
    shown = page_text(citizen_at)
    assert "Document checks" in " ".join(s.value for s in citizen_at.subheader)
    assert "Checked the passbook" in shown


def test_decision_without_a_reason_is_refused_on_the_page(seeded_file):
    citizen, draft_id = farm_draft(seeded_file, samples.land_record(name="P. Test"))
    db = database.connect(seeded_file)
    app_id = apps.submit_draft(db, citizen, draft_id)
    worker = db.execute("SELECT MIN(user_id) FROM users WHERE role = 'CASE_WORKER'").fetchone()[0]
    cases.claim(db, worker, app_id)
    review_id = next(r["review_id"] for r in dv.review_queue(db, worker) if r["application_id"] == app_id)
    at = open_app(APP_FILE, "CASE_WORKER", 60, user_id=worker)
    go(at, "Document Reviews")
    at.selectbox(key="dr_pick").set_value(review_id).run()
    next(b for b in at.button if b.label == "Record decision").click().run()
    assert at.error and dv.review_detail(db, worker, review_id)["status"] == "PENDING_CASE_WORKER_REVIEW"


def test_no_decision_is_preselected_so_nothing_is_accepted_by_accident(seeded_file):
    """The form clears after a refused submit. With no default, a second click with only a
    reason is refused instead of silently recording "Accept"."""
    citizen, draft_id = farm_draft(seeded_file, samples.land_record(name="P. Test"))
    db = database.connect(seeded_file)
    app_id = apps.submit_draft(db, citizen, draft_id)
    worker = db.execute("SELECT MIN(user_id) FROM users WHERE role = 'CASE_WORKER'").fetchone()[0]
    cases.claim(db, worker, app_id)
    review_id = next(r["review_id"] for r in dv.review_queue(db, worker) if r["application_id"] == app_id)
    at = open_app(APP_FILE, "CASE_WORKER", 60, user_id=worker)
    go(at, "Document Reviews")
    at.selectbox(key="dr_pick").set_value(review_id).run()
    assert at.radio[0].value is None
    at.text_area[0].input("The name shows only initials; please send a full-name copy.")
    next(b for b in at.button if b.label == "Record decision").click().run()
    assert at.error and dv.review_detail(db, worker, review_id)["status"] == "PENDING_CASE_WORKER_REVIEW"
    at.radio[0].set_value("REQUEST_REPLACEMENT")
    at.text_area[0].input("The name shows only initials; please send a full-name copy.")
    next(b for b in at.button if b.label == "Record decision").click().run()
    assert dv.review_detail(db, worker, review_id)["status"] == "REPLACEMENT_REQUESTED"

    # The citizen's reply form starts on the document the case worker asked to replace.
    from src import correction_service as corr
    correction_id = db.execute("SELECT MAX(correction_id) FROM correction_requests WHERE application_id = ?",
                               (app_id,)).fetchone()[0]
    assert corr.replaceable_types(db, citizen, correction_id)[0] != "LAND_RECORD"  # not first alphabetically
    assert corr.suggested_type(db, citizen, correction_id) == "LAND_RECORD"


def test_scan_fills_empty_name_and_date_but_never_overwrites_typed_ones(seeded_file):
    from src import citizen_portal
    from src.schemes import get_scheme
    db = database.connect(seeded_file)
    citizen = new_citizen(db)["user_id"]
    draft_id = ready_farm_draft(db, citizen, upload=False)
    form = apps.get_draft(db, citizen, draft_id)["form"]
    form["documents"]["LAND_RECORD"] = {"name_on_document": "", "issue_date": ""}
    form["documents"]["IDENTITY_PROOF"] = {"name_on_document": "Typed By Citizen", "issue_date": "2025-01-01"}
    apps.save_draft(db, citizen, draft_id, form)
    rules = get_scheme("DEMO-FARM").required_documents
    for rtype, data in (("LAND_RECORD", samples.land_record()), ("IDENTITY_PROOF", samples.identity_card())):
        result = dv.upload_and_scan(db, citizen, draft_id, rtype, "x.pdf", data, use_ai=False)
        citizen_portal._prefill_from_scan(db, citizen, draft_id, rtype, rules[rtype], result["review"])
    documents = apps.get_draft(db, citizen, draft_id)["form"]["documents"]
    assert documents["LAND_RECORD"] == {"name_on_document": "Priya Test", "issue_date": "2026-06-01"}
    assert documents["IDENTITY_PROOF"] == {"name_on_document": "Typed By Citizen", "issue_date": "2025-01-01"}


def test_replacing_a_file_refreshes_scanned_values_but_keeps_typed_ones(seeded_file):
    from src import citizen_portal
    from src.schemes import get_scheme
    db = database.connect(seeded_file)
    citizen = new_citizen(db)["user_id"]
    draft_id = ready_farm_draft(db, citizen, upload=False)
    rule = get_scheme("DEMO-FARM").required_documents["LAND_RECORD"]
    form = apps.get_draft(db, citizen, draft_id)["form"]
    form["documents"]["LAND_RECORD"] = {"name_on_document": "", "issue_date": ""}
    apps.save_draft(db, citizen, draft_id, form)

    def upload(data, previous=None):
        result = dv.upload_and_scan(db, citizen, draft_id, "LAND_RECORD", "x.pdf", data, use_ai=False)
        citizen_portal._prefill_from_scan(db, citizen, draft_id, "LAND_RECORD", rule, result["review"], previous)
        return result["review"]["fields"]

    first = upload(samples.land_record(name="Priya Test", date="01/06/2026"))
    second = upload(samples.land_record(name="P. Test", date="01/07/2026"), previous=first)
    doc = apps.get_draft(db, citizen, draft_id)["form"]["documents"]["LAND_RECORD"]
    assert doc == {"name_on_document": "P. Test", "issue_date": "2026-07-01"}  # both came from the old scan

    form = apps.get_draft(db, citizen, draft_id)["form"]
    form["documents"]["LAND_RECORD"]["name_on_document"] = "Priya Test"  # the citizen types it
    apps.save_draft(db, citizen, draft_id, form)
    upload(samples.land_record(name="Priya T", date="01/07/2026"), previous=second)
    assert apps.get_draft(db, citizen, draft_id)["form"]["documents"]["LAND_RECORD"]["name_on_document"] == "Priya Test"
