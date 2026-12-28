"""Security phase 1 through the real app: sign-in screens per mode, masked unassigned cases,
document reviews, safe error messages and sign out of all devices."""

import sqlite3

from streamlit.testing.v1 import AppTest

from src import auth, database, work_pages
from src import demo_secrets
from src.validation import PROJECT_ROOT
from tests.nav import go, menu_pages, open_app
from tests.security_helpers import audit_events, case_workers, submitted_application

APP_FILE = str(PROJECT_ROOT / "app.py")


def entry(role):
    at = AppTest.from_file(APP_FILE, default_timeout=60).run()
    next(b for b in at.button if b.key == f"enter_{role}").click().run()
    return at


def shown(at) -> str:
    return " ".join([m.value for m in at.markdown] + [c.value for c in at.caption] + [x.value for x in at.error]
                    + [x.value for x in at.info] + [x.value for x in at.warning])


def test_demo_mode_offers_test_accounts(seeded_file):
    at = entry("CASE_WORKER")
    assert not at.exception
    assert any(b.key == "qa_use_CASE_WORKER" for b in at.button)  # Quick Access sample-account cards


def test_production_sign_in_has_no_test_accounts_or_prefilled_password(seeded_file, monkeypatch):
    monkeypatch.setenv("WELFARE_APP_MODE", "production")
    for role in ("CASE_WORKER", "SUPERVISOR"):
        at = entry(role)
        assert not at.exception
        assert not [s for s in at.selectbox if (s.key or "").startswith("demo_pick")]
        assert not [b for b in at.button if (b.key or "").startswith("qa_use_")]
        assert at.text_input(key=f"staff_password_{role}").value == ""
        assert "python -m src.accounts" in shown(at)  # only demo logins exist in this database
        at.text_input(key=f"staff_login_{role}").input("supervisor1@welfare.demo" if role == "SUPERVISOR"
                                                       else "caseworker1@welfare.demo")
        at.text_input(key=f"staff_password_{role}").input(demo_secrets.password("STAFF"))
        next(b for b in at.button if b.label == "Sign in").click().run()
        assert at.error[0].value == auth.GENERIC_FAILURE and not menu_pages(at)
    citizen = entry("CITIZEN")
    assert not [s for s in citizen.selectbox if (s.key or "").startswith("demo_pick")]


def test_unassigned_case_shows_only_a_summary_in_the_workspace(seeded_file):
    at = open_app(APP_FILE, "CASE_WORKER", 60, state={"cw_case": "APP001"})
    go(at, "Case Workspace")
    assert not at.exception
    text = shown(at)
    assert "Only a summary is shown" in text
    assert not at.tabs  # no Documents, Notes or Case record tabs before the case is taken
    mobile = database.connect(seeded_file).execute(
        "SELECT p.mobile FROM applications a JOIN applicants p USING (applicant_id) WHERE a.application_id = 'APP001'"
    ).fetchone()[0]
    assert mobile not in text
    next(b for b in at.main.button if b.key == "take_here").click().run()
    assert not at.exception and at.tabs  # full workspace after taking it


def test_document_reviews_page_keeps_unassigned_documents_closed(seeded_file):
    db = database.connect(seeded_file)
    app = submitted_application(db)
    worker = case_workers(db)[0]
    db.close()
    at = open_app(APP_FILE, "CASE_WORKER", 60, worker)
    go(at, "Document Reviews")
    assert not at.exception
    at.toggle(key="dr_all").set_value(True).run()  # the sample documents passed, so show decided ones too
    assert app["application_id"] in at.selectbox(key="dr_pick").options[0]  # first item is selected
    assert "Take the case to open the original" in shown(at)
    assert not [b for b in at.get("download_button")]
    assert "Priya Test" not in shown(at)
    db = database.connect(seeded_file)
    assert audit_events(db, "DOCUMENT_VIEWED", worker) == []
    db.close()


def test_raw_database_errors_are_not_shown(seeded_file, monkeypatch):
    def broken(db, user_id):
        raise sqlite3.OperationalError("no such table: secret_internal_table")
    monkeypatch.setitem(work_pages.CASE_WORKER_NEW, "My Cases", broken)
    at = open_app(APP_FILE, "CASE_WORKER", 60)
    go(at, "My Cases")
    assert not at.exception
    message = " ".join(e.value for e in at.error)
    assert "reference" in message and "secret_internal_table" not in message and "sqlite" not in message.lower()


def test_staff_can_sign_out_of_all_devices(seeded_file):
    db = database.connect(seeded_file)
    worker = case_workers(db)[0]
    other_device = auth.start_session(db, worker)
    db.close()
    at = open_app(APP_FILE, "CASE_WORKER", 60, worker)
    next(b for b in at.sidebar.button if b.key == "sign_out_all").click().run()
    assert not at.exception and not menu_pages(at)
    db = database.connect(seeded_file)
    assert auth.session_user_id(db, other_device, role="CASE_WORKER") is None
    assert audit_events(db, "SIGNED_OUT_EVERYWHERE", worker)
    db.close()


def test_citizen_can_sign_out_of_all_devices(seeded_file):
    db = database.connect(seeded_file)
    other_device = auth.start_session(db, 101)
    db.close()
    at = open_app(APP_FILE, "CITIZEN", 60)
    next(b for b in at.sidebar.button if b.key == "sign_out_all").click().run()
    assert not at.exception
    db = database.connect(seeded_file)
    assert auth.session_user_id(db, other_device) is None
    db.close()
