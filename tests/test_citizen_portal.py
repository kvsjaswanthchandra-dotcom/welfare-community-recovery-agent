"""The citizen portal screens, driven end to end with Streamlit's AppTest."""

from datetime import date

import pytest

from src import application_service as apps, auth, database, eligibility, profile_service as ps
from src import upload_service as up
from src.citizen_portal import NAV_ITEMS, PAGES, SUB_PAGES
from src.validation import PROJECT_ROOT
from tests.nav import go, open_new_application, menu_pages, open_app
from tests.portal_helpers import GOOD_PROFILE, FARM_FORM, png_bytes

APP_FILE = str(PROJECT_ROOT / "app.py")


def text(at) -> str:
    return " ".join(m.value for m in at.markdown) + " " + " ".join(c.value for c in at.caption)


def new_portal(seeded_file, complete=True, name="Priya Test", login="9111111111"):
    """Register (and optionally complete the profile of) a citizen, then open the portal as them."""
    db = database.connect(seeded_file)
    try:
        account = auth.register_citizen(db, name, login, "Sunrise2026", "Sunrise2026")
        if complete:
            ps.save_profile(db, account["user_id"], {**GOOD_PROFILE, "full_name": name})
    finally:
        db.close()
    return open_app(APP_FILE, "CITIZEN", 30, account["user_id"]), account["user_id"]


@pytest.fixture(autouse=True)
def no_ai_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    from src import ai_service
    monkeypatch.setattr(ai_service, "_secret", lambda name: None)


def test_sidebar_holds_the_menu_pages_and_the_profile_summary_at_the_bottom(seeded_file):
    at, _ = new_portal(seeded_file)
    assert menu_pages(at) == NAV_ITEMS and len(NAV_ITEMS) == 7
    assert set(PAGES) == set(NAV_ITEMS) | set(SUB_PAGES)  # New Application opens from My Applications
    sidebar_nav = [b.label for b in at.sidebar.button if (b.key or '').startswith('nav_')]
    assert sidebar_nav == NAV_ITEMS  # every page is in the left sidebar
    keys = [b.key for b in at.sidebar.button]
    # Edit Profile and the two sign-out buttons come last (sign out of all devices added in security phase 1)
    assert keys[-3:] == ['sidebar_edit_profile', 'sign_out', 'sign_out_all']
    assert not [b for b in at.main.button if (b.key or '').startswith('nav_')]  # no duplicate top navigation
    assert any('My profile' in m.value for m in at.sidebar.markdown)
    assert any('Welfare Application &amp; Recovery Agent' in m.value for m in at.main.markdown)


def test_new_citizen_lands_on_complete_my_profile_and_every_page_still_opens(seeded_file):
    at, _ = new_portal(seeded_file, complete=False)
    assert at.title[0].value == "Complete My Profile"
    for page in NAV_ITEMS:
        go(at, page)
        assert not at.exception and not at.error, page


def test_complete_my_profile_form_saves_and_returns_home(seeded_file):
    at, uid = new_portal(seeded_file, complete=False)
    at.text_input(key="pf_full_name").set_value("Priya Test")
    at.date_input(key="pf_dob").set_value(date(1990, 5, 10))
    at.text_input(key="pf_mobile").set_value("9111111111")
    at.text_input(key="pf_address").set_value("12 Sample Street")
    at.text_input(key="pf_city").set_value("Sample Village 1")
    at.selectbox(key="pf_district").select("Demo North")
    at.text_input(key="pf_pin").set_value("500001")
    at.text_input(key="pf_occupation").set_value("Farmer")
    at.selectbox(key="pf_sector").select("AGRICULTURE")
    at.number_input(key="pf_size").set_value(4)
    at.selectbox(key="pf_band").select("B2")
    next(b for b in at.button if b.label == "Save profile").click().run()
    assert not at.exception and not at.error
    assert at.title[0].value == "Welcome, Priya"
    db = database.connect(seeded_file)
    assert ps.get_profile(db, uid)["complete"]
    assert db.execute("SELECT COUNT(*) FROM citizen_profiles WHERE user_id = ?", (uid,)).fetchone()[0] == 1


def test_profile_form_shows_validation_errors_and_saves_nothing(seeded_file):
    at, uid = new_portal(seeded_file, complete=False)
    at.text_input(key="pf_mobile").set_value("123")
    next(b for b in at.button if b.label == "Save profile").click().run()
    assert at.error and not at.exception
    assert database.connect(seeded_file).execute("SELECT COUNT(*) FROM citizen_profiles").fetchone()[0] == 0


def test_returning_citizen_sees_saved_profile_values(seeded_file):
    at, _ = new_portal(seeded_file)
    go(at, "My Profile")
    assert at.title[0].value == "My Profile"
    assert at.text_input(key="pf_address").value == "12 Sample Street"
    assert at.selectbox(key="pf_band").value == "B2" and at.number_input(key="pf_size").value == 4


def test_edit_profile_updates_it(seeded_file):
    at, uid = new_portal(seeded_file)
    go(at, "My Profile")
    at.text_input(key="pf_address").set_value("99 New Road")
    next(b for b in at.button if b.label == "Save profile").click().run()
    assert not at.exception and not at.error
    assert ps.get_profile(database.connect(seeded_file), uid)["address_line"] == "99 New Road"


def test_home_shows_real_counts_and_scheme_cards(seeded_file):
    at, uid = new_portal(seeded_file)
    db = database.connect(seeded_file)
    apps.start_draft(db, uid, "DEMO-FARM")
    at = open_app(APP_FILE, "CITIZEN", 30, uid)
    assert '<div class="stat-value">1</div><div class="stat-label">Drafts' in text(at)
    assert "Finish your Farmer Support Scheme application" in text(at)
    assert [b.key for b in at.button if (b.key or "").startswith("home_view_")] == [
        "home_view_DEMO-FARM", "home_view_DEMO-BIZ", "home_view_DEMO-LIVE"]


def test_eligibility_page_needs_a_complete_profile(seeded_file):
    at, _ = new_portal(seeded_file, complete=False)
    go(at, "Check Eligibility")
    assert at.info and any("complete your profile" in i.value.lower() for i in at.info)
    assert not [b for b in at.button if b.label == "Check eligibility"]


def test_eligibility_result_per_criterion_with_disclaimer_and_ai_not_connected(seeded_file):
    at, uid = new_portal(seeded_file)
    go(at, "Check Eligibility")
    at.radio(key="sq_DEMO-FARM_cultivates_land").set_value("YES")
    at.number_input(key="sq_DEMO-FARM_landholding_acres").set_value(3.0)
    next(b for b in at.button if b.label == "Check eligibility" and b.key != "check_apply").click().run()
    assert not at.exception and not at.error
    body = text(at)
    assert "Preliminary criteria appear satisfied" in body and body.count("badge-forest") >= 6
    assert "fictional demonstration assumptions for an internship prototype" not in body  # notice removed on request
    assert "AI not connected" in body and "Not run" in body
    assert not [b for b in at.button if b.label.startswith("Explain this result")]
    saved = eligibility.latest_check(database.connect(seeded_file), uid, "DEMO-FARM")
    assert saved["outcome"] == eligibility.PRELIMINARY_SATISFIED


def test_unsure_answers_ask_for_more_information(seeded_file):
    at, _ = new_portal(seeded_file)
    go(at, "Check Eligibility")
    at.radio(key="sq_DEMO-FARM_cultivates_land").set_value("UNSURE")
    next(b for b in at.button if b.label == "Check eligibility" and b.key != "check_apply").click().run()
    body = text(at)
    assert "More information required" in body and "Information still needed" in body


def test_unmet_criteria_warn_but_do_not_block_applying(seeded_file):
    at, uid = new_portal(seeded_file)
    db = database.connect(seeded_file)
    ps.save_profile(db, uid, {**GOOD_PROFILE, "income_band": "B5"})
    at = open_app(APP_FILE, "CITIZEN", 30, uid)
    go(at, "Check Eligibility")
    at.radio(key="sq_DEMO-FARM_cultivates_land").set_value("YES")
    at.number_input(key="sq_DEMO-FARM_landholding_acres").set_value(2.0)
    next(b for b in at.button if b.label == "Check eligibility" and b.key != "check_apply").click().run()
    assert "Some configured criteria are not satisfied" in text(at)
    assert any("can still apply" in w.value for w in at.info)
    at.button(key="check_apply").click().run()
    assert not at.exception and at.title[0].value == "Farmer Support Scheme"  # a draft opened


def test_ai_explanation_is_shown_only_when_connected(seeded_file, monkeypatch):
    import json
    from types import SimpleNamespace
    from src import ai_service
    at, uid = new_portal(seeded_file)
    db = database.connect(seeded_file)
    check = eligibility.run_check(db, uid, "DEMO-FARM", {"cultivates_land": "YES", "landholding_acres": "3"})
    ai_service.explain_eligibility(db, uid, check, client=SimpleNamespace(messages=SimpleNamespace(create=lambda **k: SimpleNamespace(
        content=[SimpleNamespace(type="text", text=json.dumps({"outcome": check["outcome"], "summary": "All conditions are met.",
                                                               "criteria": [{"criterion_id": c["id"], "plain_language": "ok"} for c in check["criteria"]],
                                                               "missing_information": [], "next_steps": []}))],
        stop_reason="end_turn", usage=SimpleNamespace(input_tokens=1, output_tokens=1), _request_id="r"))))
    monkeypatch.setattr(ai_service, "_secret", lambda name: "sk-test" if name == "ANTHROPIC_API_KEY" else None)
    at = open_app(APP_FILE, "CITIZEN", 30, uid)
    go(at, "Check Eligibility")
    body = text(at)
    assert "panel-ai" in body and "All conditions are met." in body and "Generated, needs review" in body
    assert "AI not connected" not in body


# --- applying -----------------------------------------------------------------------


def test_starting_an_application_creates_a_prefilled_draft_and_steps_through(seeded_file):
    at, uid = new_portal(seeded_file)
    open_new_application(at)
    at.button(key="start_DEMO-FARM").click().run()
    assert not at.exception and not at.error
    assert at.title[0].value == "Farmer Support Scheme"
    assert at.text_input(key="DRF-0001_c_mobile").value == "9111111111"
    next(b for b in at.button if b.label == "Save and continue").click().run()  # personal -> household
    at.number_input(key="DRF-0001_c_annual_household_income").set_value(150000.0)
    next(b for b in at.button if b.label == "Save and continue").click().run()
    assert not at.exception
    saved = apps.get_draft(database.connect(seeded_file), uid, "DRF-0001")
    assert saved["form"]["common"]["annual_household_income"] == "150000"
    # scheme details, then documents
    next(b for b in at.button if b.label == "Save and continue").click().run()
    assert not at.exception and "Missing" in text(at) and "Each file is checked straight away" in " ".join(i.value for i in at.info)


def test_draft_can_be_resumed_after_signing_in_again(seeded_file):
    at, uid = new_portal(seeded_file)
    db = database.connect(seeded_file)
    draft = apps.start_draft(db, uid, "DEMO-FARM")
    apps.save_draft(db, uid, draft["draft_id"], FARM_FORM)
    at = open_app(APP_FILE, "CITIZEN", 30, uid)
    go(at, "My Applications")
    assert "Drafts" in [s.value for s in at.subheader]
    at.button(key=f"apps_resume_{draft['draft_id']}").click().run()
    # Continue opens the first step that still needs something: the form is filled, documents are not.
    assert not at.exception and at.session_state["citizen_draft"] == draft["draft_id"]
    assert at.session_state["citizen_step"] == 3 and "Missing" in text(at)
    at.session_state["citizen_step"] = 0
    at.run()
    assert at.text_input(key=f"{draft['draft_id']}_c_locality").value == "Sample Village 1"
    assert db.execute("SELECT COUNT(*) FROM application_drafts WHERE user_id = ?", (uid,)).fetchone()[0] == 1


def test_review_page_blocks_submission_until_complete_and_then_submits(seeded_file):
    at, uid = new_portal(seeded_file)
    db = database.connect(seeded_file)
    draft = apps.start_draft(db, uid, "DEMO-FARM")
    apps.save_draft(db, uid, draft["draft_id"], FARM_FORM)
    at = open_app(APP_FILE, "CITIZEN", 30, uid)
    at.session_state["citizen_draft"], at.session_state["citizen_step"] = draft["draft_id"], 4
    open_new_application(at)
    assert at.error and at.button(key=f"rev_submit_{draft['draft_id']}").disabled  # documents missing
    for rtype in FARM_FORM["documents"]:
        up.save_upload(db, uid, draft["draft_id"], rtype, "d.png", png_bytes())
    at.run()
    at.checkbox(key=f"agree_{draft['draft_id']}").check().run()
    at.button(key=f"rev_submit_{draft['draft_id']}").click().run()
    assert not at.exception and not at.error
    assert at.title[0].value == "Track Application"
    assert "APP076" in text(at) and "Moved to Submitted" in text(at)
    assert db.execute("SELECT application_status FROM applications WHERE application_id='APP076'").fetchone()[0] == "SUBMITTED"


def test_second_application_for_same_scheme_is_redirected_to_the_open_one(seeded_file):
    at, uid = new_portal(seeded_file)
    db = database.connect(seeded_file)
    from tests.portal_helpers import ready_farm_draft
    app_id = apps.submit_draft(db, uid, ready_farm_draft(db, uid))
    at = open_app(APP_FILE, "CITIZEN", 30, uid)
    open_new_application(at)
    at.button(key="start_DEMO-FARM").click().run()
    assert at.title[0].value == "Track Application"
    assert any("already have an open application" in m.value for m in at.success)
    assert db.execute("SELECT COUNT(*) FROM application_drafts WHERE status='OPEN'").fetchone()[0] == 0


def test_tracking_page_for_a_new_citizen_is_an_honest_empty_state(seeded_file):
    at, _ = new_portal(seeded_file)
    go(at, "Track Application")
    assert "not submitted an application yet" in text(at)
    go(at, "My Messages")
    assert "No messages yet" in text(at)


def test_withdraw_control_works_and_records_it(seeded_file):
    at, uid = new_portal(seeded_file)
    db = database.connect(seeded_file)
    from tests.portal_helpers import ready_farm_draft
    app_id = apps.submit_draft(db, uid, ready_farm_draft(db, uid))
    at = open_app(APP_FILE, "CITIZEN", 30, uid)
    go(at, "Track Application")
    assert "Not reached yet" in text(at) and "A person reviews every" in text(at)
    at.checkbox(key=f"track_sure_{app_id}").check().run()
    at.button(key=f"track_withdraw_{app_id}").click().run()
    assert not at.exception and not at.error
    assert db.execute("SELECT application_status FROM applications WHERE application_id=?", (app_id,)).fetchone()[0] == "WITHDRAWN_BY_APPLICANT"
    assert "Withdrawn by you" in text(at)


def test_legacy_demo_citizen_sees_their_existing_application(seeded_file):
    at = open_app(APP_FILE, "CITIZEN", 30, 131)
    go(at, "Track Application")
    assert not at.exception and "APP031" in " ".join(o for s in at.selectbox for o in s.options)
    assert "Bank Processing" in text(at)
