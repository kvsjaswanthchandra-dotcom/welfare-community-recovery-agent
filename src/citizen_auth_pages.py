"""Citizen entry page: Sign In and Sign Up, and the "complete your profile" waiting page.

Every action goes through src/auth.py. The page keeps only the session token in
st.session_state; who the citizen is comes from the database on every run.
"""

import sqlite3

import streamlit as st

from src import auth, quick_access, rate_limit
from src.ui_components import e, page_header

TOKEN_KEY = "citizen_token"


def _start(token: str) -> None:
    st.session_state[TOKEN_KEY] = token


def render_entry(db: sqlite3.Connection, leave) -> None:
    """Sign In / Sign Up. `leave` is the callback that returns to the landing page."""
    left, middle, right = st.columns([1, 2, 1])
    with middle:
        st.markdown('<div class="brand" style="margin-bottom:.8rem"><span class="brand-mark">WR</span>'
                    '<div><div class="brand-name" style="color:#142B4A">Citizen portal</div>'
                    '<div class="brand-sub" style="color:#64748B">Welfare Application &amp; Recovery Agent'
                    '</div></div></div>', unsafe_allow_html=True)
        page_header("Welcome", "Create an account or sign in to find schemes and track "
                               "your applications. All schemes, people and documents here are fictional sample data.")
        sign_in_tab, sign_up_tab = st.tabs(["Sign in", "Sign up"])

        with sign_in_tab:
            quick_access.render_cards(db, "CITIZEN")  # demo mode only
        with sign_in_tab, st.form("citizen_sign_in", border=True):
            quick_access.chosen_notice("CITIZEN", st.session_state.get("si_login", ""))
            login = st.text_input("Mobile number or email", key="si_login", autocomplete="username")
            password = st.text_input("Password", type="password", key="si_password",
                                     autocomplete="current-password")
            if st.form_submit_button("Sign in", type="primary", width="stretch"):
                try:
                    password = quick_access.password_for_sign_in(db, "CITIZEN", login, password)
                    _start(auth.sign_in(db, login, password, client=rate_limit.current_client())["token"])
                    st.rerun()
                except auth.AuthFailed as problem:
                    st.error(str(problem))
        with sign_in_tab:
            quick_access.render_clear("CITIZEN")

        with sign_up_tab, st.form("citizen_sign_up", border=True):
            st.caption("New here? We only ask for what we need. You will complete your profile "
                       "next. Never enter real Aadhaar, PAN or bank numbers.")
            name = st.text_input("Full name", key="su_name", autocomplete="name")
            login = st.text_input("Mobile number (10 digits) or email", key="su_login")
            password = st.text_input("Password", type="password", key="su_password",
                                     help="At least 8 characters, with a letter and a number.",
                                     autocomplete="new-password")
            confirm = st.text_input("Confirm password", type="password", key="su_confirm",
                                    autocomplete="new-password")
            if st.form_submit_button("Create account", type="primary", width="stretch"):
                try:
                    account = auth.register_citizen(db, name, login, password, confirm)
                    _start(auth.start_session(db, account["user_id"]))
                    st.session_state["just_registered"] = account["citizen_id"]
                    st.rerun()
                except auth.InvalidRegistration as problem:
                    for message in problem.errors:
                        st.error(message)

        st.button("Back to home", key="auth_back", icon=":material/arrow_back:",
                  on_click=leave)
