"""Helpers for clicking the menu (sidebar for staff, top navigation for citizens) in AppTest tests."""


def menu_buttons(at) -> list:
    return [b for b in at.button if (b.key or "").startswith("nav_")]


def menu_pages(at) -> list[str]:
    """The page names in the sidebar menu, in order."""
    return [b.label for b in menu_buttons(at)]


def go(at, page: str):
    """Click a page in the sidebar menu and run the app again."""
    button = next((b for b in menu_buttons(at) if b.label == page), None)
    assert button is not None, f"{page} is not in the menu: {menu_pages(at)}"
    button.click().run()
    return at


def main_buttons(at) -> list:
    """Buttons on the page itself, not in the sidebar menu."""
    return [b for b in at.button if not (b.key or "").startswith("nav_")]


def open_app(app_file, role: str = "CASE_WORKER", timeout: int = 30, user_id: int | None = None,
             state: dict | None = None):
    """Start the app already inside a role's workspace (as after pressing Enter).

    The user is signed in with a real server-side session. For staff the default user is the
    first account of that role. For a citizen it is 101.
    """
    from streamlit.testing.v1 import AppTest
    from src import auth, database
    at = AppTest.from_file(app_file, default_timeout=timeout)
    at.session_state["entered"] = True
    at.session_state["portal"] = role
    connection = database.connect(database.DATABASE_PATH)
    try:
        if user_id is None:
            user_id = 101 if role == "CITIZEN" else connection.execute(
                "SELECT MIN(user_id) FROM users WHERE role = ?", (role,)).fetchone()[0]
        token = auth.start_session(connection, user_id)
    except Exception:  # no database or no tables: the app itself shows the friendly error
        token = None
    finally:
        connection.close()
    if token:
        at.session_state["citizen_token" if role == "CITIZEN" else f"staff_token_{role}"] = token
    for key, value in (state or {}).items():  # e.g. a page or case asked for before the first run
        at.session_state[key] = value
    return at.run()


def open_new_application(at):
    """New Application is not in the citizen menu: it opens from My Applications. Keeping any
    draft and step already put in session state, open it directly (as the dashboard buttons do)."""
    at.session_state["citizen_page"] = "New Application"
    return at.run()
