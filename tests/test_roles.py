"""Tests for the Supervisor backend (incl. read-only system status), role gating and the app shell."""

import pytest
from streamlit.testing.v1 import AppTest

from tests.nav import go, main_buttons, menu_pages, open_app

from src import database
from src import staff_service as svc
from src.citizen_service import AccessDenied
from src.seed import seed
from src.staff_pages import SUPERVISOR_PAGES, SYSTEM_PAGES
from src.validation import PROJECT_ROOT

APP_FILE = str(PROJECT_ROOT / "app.py")
CASE_WORKER, CITIZEN, SUPERVISOR, ADMIN = 1, 101, 3, 4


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


SUPERVISOR_CALLS = [svc.supervisor_overview, svc.list_all_applications, svc.overdue_cases,
                    svc.priority_one_cases, svc.workload, svc.audit_events]
SYSTEM_CALLS = [svc.system_overview, svc.demo_clock, svc.dataset_status, svc.run_dataset_checks,
               svc.list_demo_users, svc.system_health]


@pytest.mark.parametrize("call", SUPERVISOR_CALLS)
@pytest.mark.parametrize("user", [CASE_WORKER, CITIZEN, ADMIN, 9999])
def test_supervisor_backend_refuses_other_roles(db, call, user):
    with pytest.raises(AccessDenied):
        call(db, user)


@pytest.mark.parametrize("call", SYSTEM_CALLS)
@pytest.mark.parametrize("user", [CASE_WORKER, CITIZEN, ADMIN, 9999])  # ADMIN = retired role: no longer reaches system status
def test_system_status_backend_is_supervisor_only(db, call, user):
    with pytest.raises(AccessDenied):
        call(db, user)


def test_supervisor_figures_match_database(db):
    o = svc.supervisor_overview(db, SUPERVISOR)
    assert o["total_applications"] == 75
    overdue = svc.overdue_cases(db, SUPERVISOR)
    assert len(overdue) == db.execute(
        "SELECT COUNT(DISTINCT application_id) FROM issues "
        "WHERE issue_code = 'WF_STAGE_OVERDUE' AND status = 'OPEN'").fetchone()[0]
    assert len(svc.list_all_applications(db, SUPERVISOR)) == 75
    w = svc.workload(db, SUPERVISOR)
    assert sum(r["assigned"] for r in w["workers"]) == db.execute(
        "SELECT COUNT(*) FROM recovery_actions WHERE assigned_to_user_id IS NOT NULL").fetchone()[0]
    assert svc.audit_events(db, SUPERVISOR)["rows"] == []  # nothing has written to the log


def test_system_figures_and_dataset_checks(db):
    s = svc.system_overview(db, SUPERVISOR)
    assert s["table_counts"]["applications"] == 75
    d = svc.dataset_status(db, SUPERVISOR)
    assert d["dataset_applications"] == d["loaded_from_dataset"] == 75
    assert all(svc.run_dataset_checks(db, SUPERVISOR).values())
    h = svc.system_health(db, SUPERVISOR)
    assert h["foreign_key_problems"] == 0 and h["ai_calls_recorded"] == 0
    assert "DEMO_ADMIN" not in s["users_by_role"]  # the retired role is not shown in the app
    assert {u["role"] for u in svc.list_demo_users(db, SUPERVISOR)} >= {"CITIZEN", "CASE_WORKER", "SUPERVISOR"}


def test_supervisor_functions_do_not_write(db):
    before = [tuple(r) for r in db.execute("SELECT * FROM issues ORDER BY 1")]
    changes = db.total_changes
    for call in SUPERVISOR_CALLS:
        call(db, SUPERVISOR)
    for call in SYSTEM_CALLS:
        call(db, SUPERVISOR)
    assert db.total_changes == changes
    assert [tuple(r) for r in db.execute("SELECT * FROM issues ORDER BY 1")] == before


# --- the app --------------------------------------------------------------------------


def as_role(role):
    at = open_app(APP_FILE, role, 60)
    return at


@pytest.mark.parametrize("role, pages", [
    ("CASE_WORKER", ["Overview", "My Cases", "Case Workspace", "Application Queue", "Case Details", "Recovery Actions"]),
    ("SUPERVISOR", list(SUPERVISOR_PAGES) + ["Pending Reviews", "Evidence Review", "Assign Cases", "Decision History"]
     + list(SYSTEM_PAGES) + ["AI and OCR Status", "Scheme Configuration"]),
])
def test_every_staff_page_opens(seeded_file, role, pages):
    at = as_role(role)
    assert menu_pages(at) == pages
    for page in pages:
        go(at, page)
        assert not at.exception, (role, page, at.exception)
        assert not at.error, (role, page, [e.value for e in at.error])
        assert at.title[0].value == page


def test_every_citizen_page_opens(seeded_file):
    from src.citizen_portal import PAGES
    at = as_role("CITIZEN")
    for page in PAGES:
        go(at, page)
        assert not at.exception and not at.error, page


def test_roles_are_separate_experiences(seeded_file):
    at = as_role("SUPERVISOR")
    assert "Application Queue" not in menu_pages(at)
    assert "Audit Logs" in menu_pages(at)


def test_audit_log_shows_a_citizen_submission(seeded_file):
    from tests.test_citizen import good_form
    from src import citizen_service
    connection = database.connect(seeded_file)
    citizen_service.submit_application(connection, 101, good_form())
    connection.close()
    at = as_role("SUPERVISOR")
    go(at, "Audit Logs")
    assert at.dataframe[0].value["Event"].tolist() == ["CITIZEN_APPLICATION_SUBMITTED"]


def test_no_demo_admin_role_in_the_app(seeded_file):
    from src import landing
    assert [r[0] for r in landing.ROLE_CARDS] == ["CITIZEN", "CASE_WORKER", "SUPERVISOR"]
    at = as_role("SUPERVISOR")
    for page in ("System Overview", "System Health", "AI and OCR Status"):
        go(at, page)
        assert not at.exception and not at.error, page
        assert "Demo Admin" not in " ".join(m.value for m in at.markdown)
