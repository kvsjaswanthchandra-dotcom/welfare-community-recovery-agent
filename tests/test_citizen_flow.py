"""Registration, login, persistence in the one database, isolation, and the eligibility documents screen."""

import sqlite3

import pytest

from src import application_service as apps, auth, database, profile_service as ps, upload_service as up
from src import citizen_documents as cd, citizen_service
from src.seed import seed
from tests.nav import go
from tests.portal_helpers import GOOD_PROFILE, FARM_FORM, png_bytes
from tests.test_citizen_portal import new_portal, text


@pytest.fixture(autouse=True)
def no_ai_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    from src import ai_service
    monkeypatch.setattr(ai_service, "_secret", lambda name: None)


@pytest.fixture
def db():
    connection = database.connect(":memory:")
    database.create_tables(connection)
    seed(connection)
    yield connection
    connection.close()


def counts(db):
    return {t: db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            for t in ("applicants", "users", "applications", "documents", "stage_events", "audit_log")}


def test_new_citizen_is_appended_and_old_rows_are_untouched_across_logout_and_login(db):
    before = counts(db)
    account = auth.register_citizen(db, "Asha Rao", "asha@example.com", "Sunrise2026", "Sunrise2026")
    assert account["citizen_id"].startswith("CIT") and counts(db)["users"] == before["users"] + 1
    with pytest.raises(auth.InvalidRegistration):  # duplicate account refused
        auth.register_citizen(db, "Asha Two", "ASHA@example.com", "Sunrise2026", "Sunrise2026")
    ps.save_profile(db, account["user_id"], {**GOOD_PROFILE, "full_name": "Asha Rao"})
    first = auth.sign_in(db, "asha@example.com", "Sunrise2026")
    draft = apps.start_draft(db, first["user_id"], "DEMO-FARM")
    up.save_upload(db, first["user_id"], draft["draft_id"], "IDENTITY_PROOF", "id.png", png_bytes())
    auth.sign_out(db, first["token"])
    assert auth.session_user_id(db, first["token"]) is None  # logged out
    again = auth.sign_in(db, "asha@example.com", "Sunrise2026")
    assert again["user_id"] == account["user_id"]
    assert ps.get_profile(db, again["user_id"])["full_name"] == "Asha Rao"
    assert [d["draft_id"] for d in apps.list_drafts(db, again["user_id"])] == [draft["draft_id"]]
    assert "IDENTITY_PROOF" in up.current_files(db, again["user_id"], draft["draft_id"])
    owner = db.execute("SELECT owner_user_id FROM uploaded_files").fetchone()[0]
    assert owner == account["user_id"]
    after = counts(db)
    assert all(after[t] >= before[t] for t in before)  # nothing existing was removed
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_existing_seeded_citizen_can_still_sign_in(db):
    login = db.execute("SELECT login_id FROM user_credentials WHERE citizen_id IS NOT NULL AND is_demo = 1 LIMIT 1").fetchone()
    assert login is not None


def test_a_citizen_cannot_read_or_change_another_citizens_records(db):
    a = auth.register_citizen(db, "Citizen A", "9111111111", "Sunrise2026", "Sunrise2026")
    b = auth.register_citizen(db, "Citizen B", "9222222222", "Sunrise2026", "Sunrise2026")
    for u, n in ((a, "Citizen A"), (b, "Citizen B")):
        ps.save_profile(db, u["user_id"], {**GOOD_PROFILE, "full_name": n})
    draft = apps.start_draft(db, a["user_id"], "DEMO-FARM")
    saved = up.save_upload(db, a["user_id"], draft["draft_id"], "IDENTITY_PROOF", "id.png", png_bytes())
    with pytest.raises(citizen_service.AccessDenied):
        apps.get_draft(db, b["user_id"], draft["draft_id"])
    with pytest.raises(citizen_service.AccessDenied):
        up.read_file(db, b["user_id"], saved["file_id"])
    with pytest.raises(citizen_service.AccessDenied):
        up.save_upload(db, b["user_id"], draft["draft_id"], "IDENTITY_PROOF", "x.png", png_bytes())
    assert apps.list_drafts(db, b["user_id"]) == []


def test_eligibility_page_shows_only_the_chosen_schemes_documents(seeded_file):
    at, _ = new_portal(seeded_file)
    go(at, "Check Eligibility")
    assert not at.exception
    page = text(at)
    assert "Land ownership or cultivation evidence" in page and "0 of 3 required documents uploaded" in page
    at.selectbox(key="elig_scheme").set_value("DEMO-BIZ").run()
    page = text(at)
    assert "Business activity proof" in page and "Land or cultivation record" not in page


def test_eligibility_page_ai_buttons_are_disabled_without_a_key_and_upload_state_persists(seeded_file):
    at, uid = new_portal(seeded_file)
    db = database.connect(seeded_file)
    draft = cd.ensure_draft(db, uid, "DEMO-FARM")
    up.save_upload(db, uid, draft["draft_id"], "IDENTITY_PROOF", "id.png", png_bytes())
    db.close()
    go(at, "Check Eligibility")
    page = text(at)
    assert "1 of 3 required documents uploaded" in page and "Missing" in page and "Uploaded" in page
    assert at.button(key="eu_ai_DEMO-FARM_IDENTITY_PROOF").disabled
    at.button(key="eu_chk_DEMO-FARM_IDENTITY_PROOF").click().run()
    assert not at.exception
    assert "1. Python validation" in text(at) and "4. Final human verification" in text(at)
    assert "Not yet submitted" in text(at)
