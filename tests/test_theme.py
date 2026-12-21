"""Light and dark mode: the palettes, the toggle and that the choice survives navigation."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

from src import theme
from src.ui import THEME_KEY
from tests.nav import go, open_app

APP_FILE = str(Path(__file__).resolve().parent.parent / "app.py")


def _toggle(at, where: str):
    next(b for b in at.button if b.key == f"theme_toggle_{where}").click().run()
    return at


def test_both_palettes_define_the_same_tokens_and_the_css_uses_them():
    assert set(theme.LIGHT) == set(theme.DARK)
    for name in theme.THEMES:
        css = theme.css(name)
        assert "$" not in css.split("<style>", 1)[1].split("@import", 1)[0]  # every placeholder filled
        assert theme.PALETTES[name]["primary"] in css
    assert theme.chart_colors("dark")["bar"] != theme.chart_colors("light")["bar"]


def test_landing_toggle_switches_to_dark_and_back(seeded_file):
    at = AppTest.from_file(APP_FILE, default_timeout=30).run()
    _toggle(at, "landing")
    assert not at.exception and at.session_state[THEME_KEY] == "dark"
    assert at.query_params.get("theme") in ("dark", ["dark"])
    assert next(b for b in at.button if b.key == "theme_toggle_landing").label == "Light mode"
    _toggle(at, "landing")
    assert at.session_state[THEME_KEY] == "light"


def test_dark_mode_is_kept_through_sign_in_pages_and_staff_navigation(seeded_file):
    at = AppTest.from_file(APP_FILE, default_timeout=30).run()
    _toggle(at, "landing")
    next(b for b in at.button if b.key == "enter_CASE_WORKER").click().run()
    assert at.session_state[THEME_KEY] == "dark" and any(b.key == "theme_toggle_auth" for b in at.button)

    staff = open_app(APP_FILE, "SUPERVISOR", state={THEME_KEY: "dark"})
    go(staff, "Audit Logs")
    assert not staff.exception and staff.session_state[THEME_KEY] == "dark"
    assert staff.title[0].value == "Audit Logs"


def test_citizen_header_toggle_and_dashboard_actions(seeded_file):
    at = open_app(APP_FILE, "CITIZEN")
    assert at.title[0].value.startswith("Welcome, ")
    keys = {b.key for b in at.button}
    assert {"home_start", "home_check", "theme_toggle_portal", "switch_role"} <= keys
    _toggle(at, "portal")
    go(at, "My Applications")
    assert not at.exception and at.session_state[THEME_KEY] == "dark"
