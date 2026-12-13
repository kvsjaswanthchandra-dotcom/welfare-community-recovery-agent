"""One-click sample details: every form can be filled for a demonstration without typing."""

import pytest

from src import application_service as apps, auth, database, eligibility, profile_service as ps, sample_fill
from src import upload_service as up
from src.citizen_service import AccessDenied
from src.validation import PROJECT_ROOT
from tests.nav import go, open_app
from tests.portal_helpers import GOOD_PROFILE

APP_FILE = str(PROJECT_ROOT / "app.py")


@pytest.fixture(autouse=True)
def no_ai_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    from src import ai_service
    monkeypatch.setattr(ai_service, "_secret", lambda name: None)


def register(seeded_file, complete=False, login="9111111111"):
    db = database.connect(seeded_file)
    uid = auth.register_citizen(db, "Priya Test", login, "Sunrise2026", "Sunrise2026")["user_id"]
    if complete:
        ps.save_profile(db, uid, GOOD_PROFILE)
    db.close()
    return uid


def press(at, label):
    next(b for b in at.button if b.label == label).click().run()
    assert not at.exception and not at.error, [e.value for e in at.error]


def test_profile_button_completes_the_profile_and_keeps_what_was_entered(seeded_file):
    uid = register(seeded_file)
    at = open_app(APP_FILE, "CITIZEN", 30, uid)
    go(at, "My Profile")
    press(at, "Fill with sample details (demonstration)")
    profile = ps.get_profile(database.connect(seeded_file), uid)
    assert profile["complete"] and profile["full_name"] == "Priya Test" and profile["mobile"] == "9111111111"
    assert profile["address_line"].startswith("H.No. 2-45/A") and profile["income_band"] == "B2"
    go(at, "My Profile")  # the boxes show the saved values
    assert any(t.value.startswith("H.No. 2-45/A") for t in at.text_input)


def test_profile_fill_never_overwrites_a_filled_field(seeded_file):
    uid = register(seeded_file, complete=True)
    db = database.connect(seeded_file)
    ps.save_profile(db, uid, {**GOOD_PROFILE, "address_line": "99 Own Road"})
    sample_fill.fill_profile(db, uid)
    assert ps.get_profile(db, uid)["address_line"] == "99 Own Road"


def test_eligibility_button_answers_and_runs_the_check(seeded_file):
    uid = register(seeded_file, complete=True)
    at = open_app(APP_FILE, "CITIZEN", 30, uid)
    go(at, "Check Eligibility")
    press(at, "Fill with sample answers and check (demonstration)")
    check = eligibility.latest_check(database.connect(seeded_file), uid, "DEMO-FARM")
    assert check["answers"] == {"cultivates_land": "YES", "landholding_acres": 3.0}


@pytest.mark.parametrize("scheme_id", ["DEMO-FARM", "DEMO-BIZ", "DEMO-LIVE"])
def test_every_scheme_form_can_be_filled_and_passes_validation(seeded_file, scheme_id):
    uid = register(seeded_file, complete=True)
    db = database.connect(seeded_file)
    did = apps.start_draft(db, uid, scheme_id)["draft_id"]
    for step in (0, 1, 2):
        sample_fill.fill_draft(db, uid, did, step)
    form = apps.get_draft(db, uid, did)["form"]
    assert all(str(v).strip() for v in form["scheme"].values()), form["scheme"]
    assert form["common"]["annual_household_income"] and form["common"]["livelihood_sector"]


def test_draft_fill_is_owner_only(seeded_file):
    uid = register(seeded_file, complete=True)
    other = register(seeded_file, complete=False, login="9222222222")
    db = database.connect(seeded_file)
    did = apps.start_draft(db, uid, "DEMO-FARM")["draft_id"]
    with pytest.raises(AccessDenied):
        sample_fill.fill_draft(db, other, did, 2)


def test_whole_application_with_buttons_only(seeded_file):
    """Profile, form steps and documents filled by buttons; the application reaches Submit."""
    uid = register(seeded_file)
    at = open_app(APP_FILE, "CITIZEN", 90, uid)
    go(at, "My Profile")
    press(at, "Fill with sample details (demonstration)")
    go(at, "New Application")
    at.button(key="start_DEMO-FARM").click().run()
    for _ in range(3):
        press(at, "Fill with sample details (demonstration)")
        press(at, "Save and continue")
    press(at, "Upload correct samples for all missing documents (demonstration)")
    db = database.connect(seeded_file)
    did = apps.list_drafts(db, uid)[0]["draft_id"]
    assert set(up.current_files(db, uid, did)) == {"IDENTITY_PROOF", "INCOME_CERTIFICATE", "LAND_RECORD"}
    check = apps.validate_draft(db, uid, did)
    assert check["errors"] == [] and check["missing_documents"] == [], check
    press(at, "Save and continue")
    assert any(b.label == "Submit application" for b in at.button)
