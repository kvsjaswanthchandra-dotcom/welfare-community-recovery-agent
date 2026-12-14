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
    labels = [t.label for t in at.tabs]  # includes the tabs nested inside "Case record"
    for tab in ("Overview", "Documents and findings", "Case record", "Previous cases", "Notes", "Recommend"):
        assert tab in labels, tab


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
    go(at, "Reviews")
    assert any(b.key == f"review_{rec}" for b in at.button)
    click(at, f"review_{rec}")
    assert at.title[0].value == "Reviews" and at.session_state["review_rec"] == rec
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
    go(at, "System")  # AI and OCR status and the scheme configuration are tabs of System
    assert not at.exception and "Not connected" in " ".join(m.value for m in at.markdown)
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
    go(at, "Case Workspace")
    assert not at.exception
    picker = lambda a: a.selectbox(key="cw_case")  # noqa: E731
    assert app_id not in picker(at).options
    # Asking for an unassigned case directly never shows its record: at most the offer to take it.
    at = open_app(APP_FILE, "CASE_WORKER", 60, user_id=worker, state={"page": "Case Workspace", "cw_case": app_id})
    assert not at.exception and "Case record" not in [t.label for t in at.tabs]
    # After claiming, the assigned worker sees its record, while the other worker cannot open it.
    db = database.connect(database.DATABASE_PATH)
    cases.claim(db, worker, app_id)
    other_worker = db.execute(
        "SELECT user_id FROM users WHERE role = 'CASE_WORKER' AND user_id <> ?", (worker,)
    ).fetchone()[0]
    db.close()
    at_owner = open_app(APP_FILE, "CASE_WORKER", 60, user_id=worker)
    go(at_owner, "Case Workspace")
    assert app_id in picker(at_owner).options
    at_other = open_app(APP_FILE, "CASE_WORKER", 60, user_id=other_worker)
    go(at_other, "Case Workspace")
    assert app_id not in picker(at_other).options
    # Asked for directly, the other worker's case still does not open.
    at_other = open_app(APP_FILE, "CASE_WORKER", 60, user_id=other_worker,
                        state={"page": "Case Workspace", "cw_case": app_id})
    assert not at_other.exception and picker(at_other).value != app_id
    assert not any(app_id in m.value for m in at_other.markdown)


def _open_in_applications(at, app_id):
    """Filter the supervisor's Applications list to one case and select its row."""
    go(at, "Applications")
    at.text_input(key="sup_search").input(app_id).run()
    table = at.dataframe[0]
    assert app_id in table.value["Application"].tolist()
    at.session_state["sup_apps_table"] = {"selection": {"rows": [0], "columns": [], "cells": []}}
    at.run()


def test_supervisor_opens_an_application_from_the_list_and_goes_to_decide_it(case):
    app_id, worker, _ = case
    db = database.connect(database.DATABASE_PATH)
    cases.claim(db, worker, app_id)
    rec = cases.submit_recommendation(db, worker, app_id, "ESCALATION", "Needs a supervisor", "The documents disagree on the date.")
    at = open_app(APP_FILE, "SUPERVISOR", 60, user_id=db.execute("SELECT MIN(user_id) FROM users WHERE role = 'SUPERVISOR'").fetchone()[0])
    db.close()
    _open_in_applications(at, app_id)
    assert not at.exception and any(s.value == f"Application {app_id}" for s in at.subheader)
    assert at.session_state["sup_open_app"] == app_id
    click(at, "sup_open_review")  # "Decide the escalation" opens the evidence and decision form
    assert not at.exception and at.title[0].value == "Reviews" and at.session_state["review_rec"] == rec
    assert any("Needs a supervisor" in m.value for m in at.markdown)


def test_supervisor_opens_an_unowned_application_and_goes_to_assign_it(case):
    app_id, _, _ = case
    at = open_app(APP_FILE, "SUPERVISOR", 60)
    _open_in_applications(at, app_id)
    assert not at.exception and not [b for b in at.button if b.key == "sup_open_review"]
    click(at, "sup_open_assign")
    assert not at.exception and at.title[0].value == "Assign Cases"
    assert at.selectbox[0].value == app_id  # the chosen application is already filled in
