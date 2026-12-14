"""Tests for the Citizen Dashboard backend and pages. All data is synthetic."""

from datetime import date

import pytest
from streamlit.testing.v1 import AppTest

from tests.nav import go, main_buttons, menu_pages, open_app

from src import citizen_service as svc
from src import database
from src.seed import seed
from src.validation import PROJECT_ROOT

APP_FILE = str(PROJECT_ROOT / "app.py")
ALICE, BOB = 101, 116  # citizens CIT001 (APP001) and CIT016 (APP016)


@pytest.fixture
def db():
    connection = database.connect(":memory:")
    database.create_tables(connection)
    seed(connection)
    yield connection
    connection.close()


@pytest.fixture
def seeded_file(tmp_path, monkeypatch):
    path = tmp_path / "app.db"
    connection = database.connect(path)
    database.create_tables(connection)
    seed(connection)
    connection.close()
    monkeypatch.setattr(database, "DATABASE_PATH", path)
    return path


def good_form(**changes):
    form = {
        "mobile": "9876543210", "district": "Demo District", "locality": "",
        "livelihood_sector": "SMALL_BUSINESS", "annual_household_income": 120000.0,
        "documents": [
            {"required_type": t, "provided": True, "actual_type": t,
             "name_on_document": "Aaravi Demoraju", "issue_date": date(2026, 11, 20)}
            for t in svc.RULES["required_documents"]],
    }
    form.update(changes)
    return form


# --- access control -----------------------------------------------------------------


def test_only_citizens_can_use_the_service(db):
    for staff_id in (1, 3, 4, 99999):
        with pytest.raises(svc.AccessDenied):
            svc.list_applications(db, staff_id)


def test_applications_are_only_the_citizens_own(db):
    apps = svc.list_applications(db, ALICE)
    assert [a["application_id"] for a in apps] == ["APP001"]
    assert [a["application_id"] for a in svc.list_applications(db, BOB)] == ["APP016"]


@pytest.mark.parametrize("call", [
    svc.track_application, svc.get_fix_checklist])
def test_another_citizens_application_is_refused(db, call):
    with pytest.raises(svc.AccessDenied):
        call(db, ALICE, "APP016")
    with pytest.raises(svc.AccessDenied):
        call(db, ALICE, "APP999")  # same error as a real but foreign one


def test_dashboard_counts_match_database(db):
    summary = svc.get_dashboard(db, ALICE)
    assert summary["application_count"] == db.execute(
        "SELECT COUNT(*) FROM applications WHERE applicant_id = 'CIT001'").fetchone()[0]
    assert all(u["application_id"] == "APP001" for u in summary["latest_updates"])
    fixes = svc.get_fix_checklist(db, ALICE, "APP001")
    assert summary["open_fixes"] == len(fixes["to_fix"])


def test_tracking_matches_stored_stage(db):
    track = svc.track_application(db, 131, "APP031")
    assert track["current_stage"] == "Bank Processing"
    assert track["history"] and track["history"][-1]["stage"] == "Bank Processing"
    # Staff-only evidence (owner, recorded reason text) is not exposed.
    for issue in track["issues"]:
        assert "Recorded owner" not in issue["problem"]


# --- messages -----------------------------------------------------------------------


def test_only_approved_messages_with_text_are_shown(db):
    own = db.execute("SELECT r.action_id FROM recovery_actions r JOIN issues i USING (issue_id) "
                     "WHERE i.application_id = 'APP001' ORDER BY 1").fetchall()
    other = db.execute("SELECT r.action_id FROM recovery_actions r JOIN issues i USING (issue_id) "
                       "WHERE i.application_id = 'APP016' ORDER BY 1").fetchall()
    assert own and other
    assert svc.list_messages(db, ALICE) == []          # nothing approved with text yet
    with db:
        db.execute("UPDATE recovery_actions SET approved_message = 'Please send a new certificate.', "
                   "approval_status = 'APPROVED', reviewed_at = '2026-12-01T10:00:00' "
                   "WHERE action_id = ?", (own[0][0],))
        if len(own) > 1:                                # pending draft text must stay hidden
            db.execute("UPDATE recovery_actions SET approved_message = 'DRAFT', "
                       "approval_status = 'PENDING' WHERE action_id = ?", (own[1][0],))
        db.execute("UPDATE recovery_actions SET approved_message = 'For someone else', "
                   "approval_status = 'APPROVED' WHERE action_id = ?", (other[0][0],))
    messages = svc.list_messages(db, ALICE)
    assert [m["message"] for m in messages] == ["Please send a new certificate."]
    assert [m["message"] for m in svc.list_messages(db, BOB)] == ["For someone else"]


# --- scheme -------------------------------------------------------------------------


def test_scheme_catalogue_comes_from_configuration_and_is_labelled_demo():
    from src.schemes import load_scheme_config
    config = load_scheme_config()
    schemes = svc.list_schemes()
    assert [s["scheme_id"] for s in schemes] == list(config.schemes)
    assert all("fictional" in s["notice"].lower() for s in schemes)
    for s in schemes:
        details = svc.get_scheme_details(s["scheme_id"])
        assert {d["document_type"] for d in details["documents"]} == set(
            config.schemes[s["scheme_id"]].required_documents)


def test_my_applications_show_the_scheme_name(db):
    assert {a["scheme_name"] for a in svc.list_applications(db, ALICE)} == {"AP-CLSS"}


# --- new application ----------------------------------------------------------------


def test_submit_saves_a_linked_application_and_runs_checks(db):
    before = db.execute("SELECT COUNT(*) FROM applications").fetchone()[0]
    form = good_form()
    form["documents"][0]["provided"] = False  # INCOME_CERTIFICATE left out
    new_id = svc.submit_application(db, ALICE, form)

    assert new_id == "APP076"
    assert db.execute("SELECT COUNT(*) FROM applications").fetchone()[0] == before + 1
    assert db.execute("SELECT applicant_id FROM applications WHERE application_id = ?",
                      (new_id,)).fetchone()[0] == "CIT001"
    assert [a["application_id"] for a in svc.list_applications(db, ALICE)][0] == new_id
    assert new_id not in [a["application_id"] for a in svc.list_applications(db, BOB)]
    assert svc.track_application(db, ALICE, new_id)["current_stage"] == "Submitted"
    to_fix = svc.get_fix_checklist(db, ALICE, new_id)["to_fix"]
    assert [(i["code"], i["item"]) for i in to_fix] == [("DOC_MISSING", "Income certificate")]
    assert db.execute("SELECT COUNT(*) FROM audit_log WHERE application_id = ?",
                      (new_id,)).fetchone()[0] == 1
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_existing_seventy_five_applications_are_untouched(db):
    snapshot = db.execute("SELECT * FROM applications ORDER BY 1").fetchall()
    svc.submit_application(db, ALICE, good_form())
    after = db.execute("SELECT * FROM applications WHERE application_id <> 'APP076' ORDER BY 1").fetchall()
    assert [tuple(r) for r in after] == [tuple(r) for r in snapshot]


@pytest.mark.parametrize("change, fragment", [
    ({"mobile": "12345"}, "Mobile"),
    ({"mobile": "5876543210"}, "Mobile"),
    ({"annual_household_income": -5.0}, "income"),
    ({"annual_household_income": float("nan")}, "income"),
    ({"annual_household_income": "lots"}, "income"),
    ({"livelihood_sector": "PIRATE"}, "sector"),
    ({"district": ""}, "District"),
    ({"district": "123456789012"}, "long numbers"),
    ({"locality": "acct 1234 5678 9012"}, "long numbers"),
])
def test_bad_form_is_rejected_and_nothing_is_saved(db, change, fragment):
    before = db.execute("SELECT COUNT(*) FROM applications").fetchone()[0]
    with pytest.raises(svc.InvalidSubmission) as problem:
        svc.submit_application(db, ALICE, good_form(**change))
    assert fragment in " ".join(problem.value.errors)
    assert db.execute("SELECT COUNT(*) FROM applications").fetchone()[0] == before


def test_bad_document_details_are_rejected(db):
    form = good_form()
    form["documents"][0]["issue_date"] = date(2030, 1, 1)
    form["documents"][1]["name_on_document"] = "  "
    form["documents"][2]["actual_type"] = "AADHAAR_CARD"
    with pytest.raises(svc.InvalidSubmission) as problem:
        svc.submit_application(db, ALICE, form)
    assert len(problem.value.errors) == 3


def test_staff_cannot_submit(db):
    with pytest.raises(svc.AccessDenied):
        svc.submit_application(db, 1, good_form())


def test_no_bank_or_identity_columns_are_written(db):
    new_id = svc.submit_application(db, ALICE, good_form())
    row = db.execute("SELECT bank_reference, ifsc_reference, bank_account_status "
                     "FROM applications WHERE application_id = ?", (new_id,)).fetchone()
    assert tuple(row) == (None, None, None)


# --- the page -----------------------------------------------------------------------


def citizen_app(seeded_file):
    at = open_app(APP_FILE, "CITIZEN", 30)
    return at


def test_every_citizen_page_renders(seeded_file):
    at = citizen_app(seeded_file)
    for page in svc_pages():
        go(at, page)
        assert not at.exception, (page, at.exception)
        assert not at.error, (page, [e.value for e in at.error])


def svc_pages():
    from src.citizen_portal import NAV_ITEMS
    return list(NAV_ITEMS)  # New Application opens from My Applications (tested in test_citizen_portal)


def test_home_shows_database_count(seeded_file):
    at = citizen_app(seeded_file)
    assert at.title[0].value == "Welcome, Aaravi"
    assert "<div class=\"stat-value\">1</div><div class=\"stat-label\">All applications" in " ".join(m.value for m in at.markdown)


def test_case_worker_dashboard_still_default(seeded_file):
    at = open_app(APP_FILE, timeout=30)
    assert not at.exception
    assert at.title[0].value == "Overview"


def test_switching_citizen_changes_the_data(seeded_file):
    at = open_app(APP_FILE, "CITIZEN", 30, 131)
    go(at, "My Applications")
    text = " ".join(m.value for m in at.markdown)
    assert "APP031" in text and "APP001" not in text
