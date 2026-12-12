"""Streamlit app for the Stalled Application Recovery Assistant (one app, four roles).

Run: venv\\Scripts\\python.exe -m streamlit run app.py   (from the project folder)
Synthetic data only. Three roles: Citizen, Case Worker, Supervisor. The role of the chosen
user is always read from the database, and every page checks it again in its backend.
"""

import sqlite3

import streamlit as st

from src import auth, citizen_auth_pages, citizen_portal, citizen_service, landing
from src import dashboard_data as data
from src import dashboard_pages as pages
from src import sidebar_info, staff_auth_pages, staff_pages, staff_service, work_pages
from src.ui import inject_css, nav_icon

CITIZEN, CASE_WORKER, SUPERVISOR = "CITIZEN", "CASE_WORKER", "SUPERVISOR"

def _db_only(render):
    """The original case worker pages take only the database."""
    return lambda db, user_id: render(db)


CASE_WORKER_PAGES = {
    "Overview": _db_only(pages.render_overview),
    **work_pages.CASE_WORKER_NEW,
    "Application Queue": _db_only(pages.render_queue),
    "Case Details": _db_only(pages.render_case),
    "Recovery Actions": _db_only(pages.render_actions),
}

# role -> (label, pages). Case worker pages take only the database; the others also
# take the signed-in user_id. The case worker keeps the original "page" state key.
ROLES = {
    CASE_WORKER: ("Case Worker", CASE_WORKER_PAGES, "page"),
    CITIZEN: ("Citizen", citizen_portal.PAGES, "citizen_page"),
    SUPERVISOR: ("Supervisor", {**staff_pages.SUPERVISOR_PAGES, **work_pages.SUPERVISOR_NEW,
                                **staff_pages.SYSTEM_PAGES, **work_pages.SYSTEM_NEW}, "page_supervisor"),
}

st.set_page_config(page_title="Welfare Recovery Assistant", page_icon=":material/handshake:",
                   layout="wide")
inject_css()


def go_to_page(page_key: str, page_name: str) -> None:
    """Menu button action. Pages read the same state key, so their own links keep working."""
    st.session_state[page_key] = page_name


def leave_workspace() -> None:
    """Back to the landing page. Menu pages and picked users are kept."""
    st.session_state["entered"] = False


if not st.session_state.get("entered"):
    landing.render_landing()
    st.stop()

role = st.session_state.get("portal")
if role not in ROLES:
    leave_workspace()
    st.rerun()
label, role_pages, page_key = ROLES[role]


def sign_out_staff() -> None:
    token = st.session_state.pop(staff_auth_pages.token_key(role), None)
    try:
        with data.database_session() as sign_out_db:
            auth.sign_out(sign_out_db, token)
    except (data.DatabaseUnavailable, sqlite3.Error):
        pass
    leave_workspace()


def sign_out_citizen() -> None:
    """Revoke the session on the server, then return to the landing page."""
    token = st.session_state.pop(citizen_auth_pages.TOKEN_KEY, None)
    try:
        with data.database_session() as sign_out_db:
            auth.sign_out(sign_out_db, token)
    except (data.DatabaseUnavailable, sqlite3.Error):
        pass
    leave_workspace()


# Citizens must sign in. Who they are comes from their server-side session on every run,
# never from anything chosen on the screen.
citizen_user = citizen_name = None
if role == CITIZEN:
    try:
        with data.database_session() as auth_db:
            citizen_user = auth.session_user_id(auth_db, st.session_state.get(citizen_auth_pages.TOKEN_KEY))
            if citizen_user is None:
                st.session_state.pop(citizen_auth_pages.TOKEN_KEY, None)
                citizen_auth_pages.render_entry(auth_db, leave_workspace)
                st.stop()
            row = auth_db.execute("SELECT display_name FROM users WHERE user_id = ?",
                                  (citizen_user,)).fetchone()
            citizen_name = row["display_name"]
    except data.DatabaseUnavailable as problem:
        st.error(f"{problem} Create it with `python -m src.seed`, then reload this page.")
        st.stop()
    except sqlite3.Error as problem:
        st.error("The citizen sign-in tables are missing or unreadable. Run "
                 f"`python -m src.migrate --apply`. ({problem})")
        st.stop()

# Staff must sign in too. Their identity and role come from the server-side session on
# every run, never from anything chosen on the screen.
staff_user = staff_name = None
if role != CITIZEN:
    try:
        with data.database_session() as auth_db:
            key = staff_auth_pages.token_key(role)
            staff_user = auth.session_user_id(auth_db, st.session_state.get(key), role=role)
            if staff_user is None:
                st.session_state.pop(key, None)
                staff_auth_pages.render_staff_entry(auth_db, role, leave_workspace)
                st.stop()
            staff_name = auth_db.execute("SELECT display_name FROM users WHERE user_id = ?",
                                         (staff_user,)).fetchone()["display_name"]
    except data.DatabaseUnavailable as problem:
        st.error(f"{problem} Create it with `python -m src.seed`, then reload this page.")
        st.stop()
    except sqlite3.Error as problem:
        st.error("The staff sign-in tables are missing or unreadable. Run "
                 f"`python -m src.migrate --apply`. ({problem})")
        st.stop()

if role == CITIZEN:  # the citizen portal has top navigation and no sidebar
    try:
        with data.database_session() as portal_db:
            staff_service.require_role(portal_db, citizen_user, CITIZEN)
            citizen_portal.render_portal(portal_db, citizen_user, citizen_name, sign_out_citizen,
                                         leave_workspace)
    except citizen_service.AccessDenied as problem:
        st.error(f"Access denied: {problem}")
    except data.DatabaseUnavailable as problem:
        st.error(f"{problem} Create it with `python -m src.seed`, then reload this page.")
    except sqlite3.Error as problem:
        st.error(f"The database returned an error: {problem}")
    st.stop()

with st.sidebar:
    st.markdown('<div class="brand"><span class="brand-mark">WR</span>'
                '<div><div class="brand-name">Welfare Recovery</div>'
                f'<div class="brand-sub">{label} workspace</div></div></div>',
                unsafe_allow_html=True)
    st.button("Switch role", key="switch_role", icon=":material/arrow_back:",
              width="stretch", on_click=leave_workspace)
    user_id = staff_user
    st.caption(f"Signed in as **{staff_name}**")
    st.button("Sign out", key="sign_out", icon=":material/logout:", width="stretch",
              on_click=sign_out_staff)

    if st.session_state.get(page_key) not in role_pages:
        st.session_state[page_key] = next(iter(role_pages))
    page = st.session_state[page_key]
    st.markdown('<p class="nav-label">Menu</p>', unsafe_allow_html=True)
    for name in role_pages:
        st.button(name, key=f"nav_{page_key}_{name}", icon=nav_icon(name),
                  type="primary" if name == page else "tertiary", width="stretch",
                  on_click=go_to_page, args=(page_key, name))

    st.divider()
    applicant_slot = st.container()  # filled after the page runs, so it shows the case just chosen
    st.divider()
    try:
        st.caption(f"Today: {data.demo_date()}",
                   help="The date used for all time checks, so results stay the same.")
    except (OSError, KeyError, ValueError):
        st.caption("Today: not set")

try:
    with data.database_session() as db:
        if user_id is None:
            st.warning(f"No {label} users were found. Load the demo data with "
                       "`python -m src.seed`.")
        else:
            try:
                # The role comes from the database, not from the selector's text.
                staff_service.require_role(db, user_id, role)
                if page not in role_pages:  # cannot happen through the menu
                    raise citizen_service.AccessDenied("That page is not part of this role.")
                role_pages[page](db, user_id)
                if role in (CASE_WORKER, SUPERVISOR):
                    with applicant_slot:
                        sidebar_info.staff_applicant(db, role)
            except citizen_service.AccessDenied as problem:
                st.error(f"Access denied: {problem}")
except data.DatabaseUnavailable as problem:
    st.error(f"{problem} Create it with `python -m src.seed`, then reload this page.")
except sqlite3.Error as problem:
    st.error(f"The database returned an error: {problem}")
