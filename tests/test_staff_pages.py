"""The Case Worker and Supervisor screens, driven through the real app."""

import pytest

from src import application_service as apps, case_service as cases, database
from src.validation import PROJECT_ROOT
from tests.nav import go, menu_pages, open_app
from tests.portal_helpers import new_citizen, ready_farm_draft

APP_FILE = str(PROJECT_ROOT / "app.py")


def text(at) -> str:
    return " ".join([m.value for m in at.markdown] + [c.value for c in at.caption] + [s.value for s in at.subheader]
                    + [e.value for e in at.error] + [s.value for s in at.success])


@pytest.fixture
def case(seeded_file):
    db = database.connect(seeded_file)
    citizen = new_citizen(db)
    app_id = apps.submit_draft(db, citizen["user_id"], ready_farm_draft(db, citizen["user_id"]))
    worker = db.execute("SELECT MIN(user_id) FROM users WHERE role = 'CASE_WORKER'").fetchone()[0]
    db.close()
    return app_id, worker, citizen["user_id"]


def click(at, key):
    next(b for b in at.button if b.key == key).click().run()


def test_unassigned_case_can_be_taken_from_my_cases(case):
    app_id, worker, _ = case
    at = open_app(APP_FILE, "CASE_WORKER", 60, user_id=worker)
    go(at, "My Cases")
    click(at, f"claim_{app_id}")
    assert not at.exception and not at.error
    db = database.connect(database.DATABASE_PATH)
    assert cases.assignee(db, app_id) == worker


def test_workspace_separates_python_ocr_and_ai_and_says_ai_is_not_connected(case, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    app_id, worker, _ = case
    db = database.connect(database.DATABASE_PATH)
    cases.claim(db, worker, app_id)
    at = open_app(APP_FILE, "CASE_WORKER", 60, user_id=worker)
    at.session_state["cw_case"] = app_id
    go(at, "Case Workspace")
    assert not at.exception and not at.error
    assert any(b.label == "Analyse this document" for b in at.button)
    assert "Python rule checks, OCR text reading" in text(at) and "AI: not connected" in text(at)
    assert [t.label for t in at.tabs][:3] == ["Overview", "Documents and findings", "Previous cases"]


def test_correction_is_saved_as_a_draft_then_verified_and_the_citizen_sees_only_the_verified_text(case):
    app_id, worker, citizen_id = case
    db = database.connect(database.DATABASE_PATH)
    cases.claim(db, worker, app_id)
    at = open_app(APP_FILE, "CASE_WORKER", 60, user_id=worker)
    at.session_state["cw_case"] = app_id
    go(at, "Case Workspace")
    at.text_area(key="corr_text").input("Please upload a clearer copy of your income certificate.")
    next(b for b in at.button if b.label == "Save draft").click().run()
    assert apps.verified_corrections(db, citizen_id) == []
    cid = cases.corrections(db, worker, app_id)[0]["correction_id"]
    click(at, f"verify_{cid}")
    assert "clearer copy" in apps.verified_corrections(db, citizen_id)[0]["message"]
    citizen = open_app(APP_FILE, "CITIZEN", 60, user_id=citizen_id)
    go_page = next(b for b in citizen.button if b.label == "My Messages")
    go_page.click().run()
    assert "clearer copy" in text(citizen)


def test_supervisor_must_give_a_reason_and_decision_shows_for_the_case_worker(case):
    app_id, worker, _ = case
    db = database.connect(database.DATABASE_PATH)
    cases.claim(db, worker, app_id)
    rec = cases.submit_recommendation(db, worker, app_id, "ESCALATION", "Needs a supervisor", "The documents disagree on the date.")
    supervisor = db.execute("SELECT MIN(user_id) FROM users WHERE role = 'SUPERVISOR'").fetchone()[0]
    at = open_app(APP_FILE, "SUPERVISOR", 60, user_id=supervisor)
    go(at, "Pending Reviews")
    assert any(b.key == f"review_{rec}" for b in at.button)
    click(at, f"review_{rec}")
    assert at.title[0].value == "Evidence Review"
    assert any("Needs a supervisor" in m.value for m in at.markdown)
    at.text_area(key="decision_reason").input("no")
    next(b for b in at.button if b.label == "Approve").click().run()
    assert at.error and "reason" in at.error[0].value
    assert db.execute("SELECT status FROM recommendations WHERE rec_id = ?", (rec,)).fetchone()[0] == "SUBMITTED"
    at.text_area(key="decision_reason").input("Reviewed the evidence; the escalation is justified.")
    next(b for b in at.button if b.label == "Approve").click().run()
    assert db.execute("SELECT status FROM recommendations WHERE rec_id = ?", (rec,)).fetchone()[0] == "APPROVED"
    worker_at = open_app(APP_FILE, "CASE_WORKER", 60, user_id=worker)
    worker_at.session_state["cw_case"] = app_id
    go(worker_at, "Case Workspace")
    assert any("Approve by supervisor" in m.value for m in worker_at.markdown)
    assert any("Reviewed the evidence" in m.value for m in worker_at.markdown)


def test_supervisor_system_pages_open_and_state_ai_is_not_connected(seeded_file, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    at = open_app(APP_FILE, "SUPERVISOR", 60)
    go(at, "AI and OCR Status")
    assert not at.exception and "Not connected" in " ".join(m.value for m in at.markdown)
    go(at, "Scheme Configuration")
    assert at.success and "valid" in at.success[0].value


def test_citizen_reply_shows_on_tracking_page_and_case_worker_verifies_it_in_the_workspace(case):
    from src import correction_service as corr
    from tests.portal_helpers import png_bytes
    app_id, worker, citizen_id = case
    db = database.connect(database.DATABASE_PATH)
    cases.claim(db, worker, app_id)
    cid = cases.draft_correction(db, worker, app_id, "Please upload a clearer income certificate.")
    cases.verify_correction(db, worker, cid, "Please upload a clearer income certificate.")
    citizen = open_app(APP_FILE, "CITIZEN", 60, user_id=citizen_id)
    go(citizen, "Track Application")
    assert not citizen.exception and "Send replacement document" in [b.label for b in citizen.button]
    corr.submit_reply(db, citizen_id, cid, "INCOME_CERTIFICATE", "new.png", png_bytes())
    citizen = open_app(APP_FILE, "CITIZEN", 60, user_id=citizen_id)
    go(citizen, "Track Application")
    assert "A case worker is checking your document" in text(citizen)
    at = open_app(APP_FILE, "CASE_WORKER", 60, user_id=worker)
    at.session_state["cw_case"] = app_id
    go(at, "Case Workspace")
    assert not at.exception and "Citizen replies" in text(at)
    at.text_area(key=f"outnote_{corr.responses(db, worker, app_id)[0]['response_id']}").input("Clear and complete copy.")
    click(at, f"out_ACCEPTED_{corr.responses(db, worker, app_id)[0]['response_id']}")
    assert corr.citizen_replies(db, citizen_id, app_id)[0]["status"] == "ACCEPTED"


def test_unassigned_case_is_not_exposed_in_case_details_even_after_submission(case):
    app_id, worker, _ = case
    at = open_app(APP_FILE, "CASE_WORKER", 60, user_id=worker)
    go(at, "Case Details")
    assert not at.exception
    assert app_id not in at.selectbox[0].options
    at.session_state["case_id"] = app_id
    at.run()
    assert not at.exception
    assert at.selectbox[0].value != app_id
    # After claiming, the assigned worker sees it in Case Details, while the other worker does not.
    db = database.connect(database.DATABASE_PATH)
    cases.claim(db, worker, app_id)
    other_worker = db.execute(
        "SELECT user_id FROM users WHERE role = 'CASE_WORKER' AND user_id <> ?", (worker,)
    ).fetchone()[0]
    db.close()
    at_owner = open_app(APP_FILE, "CASE_WORKER", 60, user_id=worker)
    go(at_owner, "Case Details")
    assert app_id in at_owner.selectbox[0].options
    at_other = open_app(APP_FILE, "CASE_WORKER", 60, user_id=other_worker)
    go(at_other, "Case Details")
    assert app_id not in at_other.selectbox[0].options
