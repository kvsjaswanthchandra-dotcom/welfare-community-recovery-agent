from pathlib import Path

from streamlit.testing.v1 import AppTest

from src import ui_components as ui
from tests.nav import menu_pages, open_app

APP_FILE = str(Path(__file__).resolve().parent.parent / "app.py")
ROLES = ["CITIZEN", "CASE_WORKER", "SUPERVISOR"]


def test_app_opens_on_landing_with_exactly_three_role_cards(seeded_file):
    at = AppTest.from_file(APP_FILE, default_timeout=30).run()
    assert not at.exception
    assert [b.key for b in at.button if (b.key or "").startswith("enter_")] == \
        [f"enter_{r}" for r in ROLES]
    assert len(at.sidebar.button) == 0  # no workspace menu on the landing page


def test_each_staff_enter_button_opens_that_roles_sign_in_not_the_workspace(seeded_file):
    for role in ["CASE_WORKER", "SUPERVISOR"]:
        at = AppTest.from_file(APP_FILE, default_timeout=30).run()
        assert not any(s.key == f"user_{role}" for s in at.selectbox)  # no demo picker any more
        next(b for b in at.button if b.key == f"enter_{role}").click().run()
        assert not at.exception and not menu_pages(at), role
        assert at.session_state["portal"] == role
        assert [t.value for t in at.title] == [f"{role.replace('_', ' ').title()} sign-in"]


def test_switch_role_returns_to_landing(seeded_file):
    at = open_app(APP_FILE, "SUPERVISOR")
    next(b for b in at.sidebar.button if b.key == "switch_role").click().run()
    assert any((b.key or "").startswith("enter_") for b in at.button)


def test_landing_works_without_a_database(tmp_path, monkeypatch):
    from src import database
    monkeypatch.setattr(database, "DATABASE_PATH", tmp_path / "nothing.db")
    at = AppTest.from_file(APP_FILE, default_timeout=30).run()
    assert not at.exception


def test_components_escape_dynamic_text():
    attack = '<script>alert(1)</script>'
    for html in (ui.badge(attack), ui.case_card_html(attack, attack, "P1", "OPEN"),
                 ui.stat_card_html(attack, attack),
                 ui.timeline_html([{"title": attack, "detail": attack, "when": attack}]),
                 ui.checklist_html([{"title": attack, "detail": attack}])):
        assert "<script>" not in html


def test_status_and_priority_badges_have_text_labels():
    assert "Open" in ui.status_badge_html("OPEN") and "P1" in ui.priority_badge_html("P1")
    assert "badge-terracotta" in ui.priority_badge_html("P1")
    assert "Unknown" in ui.status_badge_html(None)


def test_no_emoji_in_status_wording():
    from src.ui import PRIORITY_BADGE, STATUS_BADGE
    for text in [*PRIORITY_BADGE.values(), *STATUS_BADGE.values()]:
        assert all(ord(c) < 0x2600 or c in "✓✕" for c in text), text


def test_citizen_card_has_no_user_picker_and_leads_to_sign_in(seeded_file):
    at = AppTest.from_file(APP_FILE, default_timeout=30).run()
    assert not any(s.key == "user_CITIZEN" for s in at.selectbox)
    next(b for b in at.button if b.key == "enter_CITIZEN").click().run()
    assert not at.exception
    assert [t.label for t in at.tabs] == ["Sign in", "Sign up"]
    assert len(at.sidebar.button) == 0  # no workspace menu before signing in
