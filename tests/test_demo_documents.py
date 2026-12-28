"""Demonstration sample documents: each one gives the outcome it promises, through the real check."""

import pytest

from src import application_service as apps, database, demo_documents as demo, document_verification as dv
from src.citizen_service import AccessDenied
from src.validation import PROJECT_ROOT
from tests.nav import go, open_new_application, open_app
from tests.portal_helpers import new_citizen, ready_farm_draft
from tests.test_staff_workflow import db, no_key  # noqa: F401  (fixtures)

APP_FILE = str(PROJECT_ROOT / "app.py")
STATUS = {"Checks passed": "CHECKS_PASSED", "Document problem": "BLOCKED", "Manual review": "PENDING_CASE_WORKER_REVIEW",
          "Unable to verify": "PENDING_CASE_WORKER_REVIEW"}


def farm(db, tenure="OWNED", login="9111111111"):
    citizen = new_citizen(db, login=login, mobile=login)["user_id"]
    draft_id = ready_farm_draft(db, citizen, upload=False)
    form = apps.get_draft(db, citizen, draft_id)["form"]
    form["scheme"]["land_tenure"] = tenure
    apps.save_draft(db, citizen, draft_id, form)
    return citizen, draft_id


def check_every_choice(db, citizen, draft_id):
    draft = apps.get_draft(db, citizen, draft_id)
    from src.schemes import get_scheme
    seen = []
    for rtype in get_scheme(draft["scheme_id"]).required_documents:
        for choice in demo.choices(db, citizen, draft_id, rtype):
            name, data = demo.build(db, citizen, draft_id, rtype, choice["key"])
            result = dv.upload_and_scan(db, citizen, draft_id, rtype, name, data, use_ai=False)
            assert result["saved"], (rtype, choice)
            assert result["review"]["status"] == STATUS[choice["expect"]], (rtype, choice, result["review"]["reasons"])
            seen.append((rtype, choice["key"]))
    return seen


def test_every_farm_sample_gives_the_promised_outcome(db):
    citizen, draft_id = farm(db)
    seen = check_every_choice(db, citizen, draft_id)
    assert ("LAND_RECORD", "land_ok") in seen and ("LAND_RECORD", "land_initials") in seen
    assert ("LAND_RECORD", "lease_ok") not in seen  # owned land: a lease is not offered


def test_lease_sample_is_offered_and_passes_only_for_leased_land(db):
    citizen, draft_id = farm(db, tenure="LEASED")
    keys = [c["key"] for c in demo.choices(db, citizen, draft_id, "LAND_RECORD")]
    assert "lease_ok" in keys
    check_every_choice(db, citizen, draft_id)


@pytest.mark.parametrize("scheme_id", ["DEMO-BIZ", "DEMO-LIVE"])
def test_other_schemes_get_their_own_samples(db, scheme_id):
    citizen = new_citizen(db)["user_id"]
    draft_id = apps.start_draft(db, citizen, scheme_id)["draft_id"]
    seen = check_every_choice(db, citizen, draft_id)
    assert any(k == "correct" for _, k in seen)


def test_samples_are_made_for_the_owner_only(db):
    citizen, draft_id = farm(db)
    other = new_citizen(db, login="9222222222", mobile="9222222222")["user_id"]
    with pytest.raises(AccessDenied):
        demo.build(db, other, draft_id, "LAND_RECORD", "land_ok")
    with pytest.raises(ValueError):
        demo.build(db, citizen, draft_id, "LAND_RECORD", "not_a_sample")


def test_samples_say_they_are_synthetic(db):
    citizen, draft_id = farm(db)
    for choice in demo.choices(db, citizen, draft_id, "LAND_RECORD"):
        _, data = demo.build(db, citizen, draft_id, "LAND_RECORD", choice["key"])
        assert data.startswith(b"%PDF") and (b"SYNTHETIC SAMPLE" in data or choice["key"] == "blank")


def test_sample_option_can_be_switched_off(monkeypatch, tmp_path):
    settings = tmp_path / "demo_settings.json"
    settings.write_text('{"demo_date": "2026-12-08", "sample_documents": false}', encoding="utf-8")
    monkeypatch.setattr(demo, "SETTINGS_FILE", settings)
    assert demo.enabled() is False


def test_use_this_sample_button_on_the_documents_step(seeded_file):
    db = database.connect(seeded_file)
    citizen, draft_id = farm(db)
    db.close()
    at = open_app(APP_FILE, "CITIZEN", 60, citizen)
    at.session_state["citizen_draft"], at.session_state["citizen_step"] = draft_id, 3
    open_new_application(at)
    at.selectbox(key=f"sample_pick_{draft_id}_LAND_RECORD").set_value("land_ok").run()
    at.button(key=f"sample_use_{draft_id}_LAND_RECORD").click().run()
    assert not at.exception
    assert any("Checks passed" in s.value for s in at.success)
    db = database.connect(seeded_file)
    form = apps.get_draft(db, citizen, draft_id)["form"]
    assert form["documents"]["LAND_RECORD"]["name_on_document"] == "Priya Test"  # filled from the scan
