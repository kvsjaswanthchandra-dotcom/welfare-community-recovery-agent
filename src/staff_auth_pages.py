"""Sign-in screen for staff. There is no registration. In demo mode accounts are seeded with the
development-only credentials in docs/DEMO_CREDENTIALS.md; in production an operator creates them
with `python -m src.accounts`."""

import sqlite3

import streamlit as st

from src import app_mode, auth, quick_access, rate_limit
from src.ui_components import e, page_header

def token_key(role: str) -> str:
    return f"staff_token_{role}"

ROLE_LABEL = {"CASE_WORKER": "Case Worker", "SUPERVISOR": "Supervisor"}


def render_staff_entry(db: sqlite3.Connection, role: str, leave) -> None:
    label = ROLE_LABEL[role]
    st.markdown(f'<div class="brand" style="margin-bottom:.4rem"><span class="brand-mark">WR</span><div>'
                f'<div class="brand-name" style="color:#142B4A">{e(label)} sign-in</div>'
                '<div class="brand-sub" style="color:#64748B">Welfare Recovery · staff access</div></div></div>',
                unsafe_allow_html=True)
    page_header(f"{label} sign-in", "Staff do not register: accounts are created by the department. "
                "All people and cases here are fictional sample data.")
    quick_access.render_cards(db, role)  # demo mode only: fictional sample accounts, password kept on the server
    if app_mode.is_production() and not db.execute(
            "SELECT 1 FROM user_credentials c JOIN users u USING (user_id) WHERE u.role = ? AND c.is_active = 1 "
            "AND c.is_demo = 0 LIMIT 1", (role,)).fetchone():
        st.info("No sign-in has been set up for this role yet. An administrator creates staff logins on the "
                "server with `python -m src.accounts`.")
    with st.form(f"staff_signin_{role}"):
        quick_access.chosen_notice(role, st.session_state.get(f"staff_login_{role}", ""))
        login = st.text_input("Staff email", key=f"staff_login_{role}", autocomplete="username")
        password = st.text_input("Password", type="password", key=f"staff_password_{role}",
                                 autocomplete="current-password")
        if st.form_submit_button("Sign in", type="primary", width="stretch"):
            try:
                password = quick_access.password_for_sign_in(db, role, login, password)
                result = auth.sign_in(db, login, password, role=role, client=rate_limit.current_client())
            except auth.AuthFailed as problem:
                st.error(str(problem))
            else:
                st.session_state[token_key(role)] = result["token"]
                st.rerun()
    quick_access.render_clear(role)
    st.button("Back to home", key="auth_back", icon=":material/arrow_back:", on_click=leave)
