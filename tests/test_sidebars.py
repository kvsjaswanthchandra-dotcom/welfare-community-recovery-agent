"""Sidebar panels: citizen profile, and the applicant in focus for case worker and supervisor."""

from streamlit.testing.v1 import AppTest

from src.validation import PROJECT_ROOT
from tests.nav import go, open_app

APP_FILE = str(PROJECT_ROOT / "app.py")


def test_staff_sidebar_shows_applicant_of_the_case_in_focus(seeded_file):
    at = open_app(APP_FILE, "CASE_WORKER")
    assert not at.exception
    assert any("Open a case" in c.value for c in at.sidebar.caption)
    at.session_state["cw_case"] = "APP001"  # unassigned in the sample data
    go(at, "Case Workspace")
    assert not at.exception
    # Security phase 1: no contact details for a case nobody has taken yet.
    text = " ".join(m.value for m in at.sidebar.markdown)
    assert "Mobile" not in text
    assert any("Take this case" in c.value for c in at.sidebar.caption)
    next(b for b in at.main.button if b.key == "take_here").click().run()
    assert not at.exception
    text = " ".join(m.value for m in at.sidebar.markdown)
    assert "Applicant in focus" in text and "APP001" in text and "Mobile" in text


def test_supervisor_dashboard_loads(seeded_file):
    for role in ("SUPERVISOR",):
        at = open_app(APP_FILE, role)
        assert not at.exception, role
