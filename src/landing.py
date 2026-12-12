"""The landing page: what the service is, and one entry card for each role.

Entering sets the role in session state; app.py then shows that role's workspace.
Citizens sign up or sign in there. Staff sign in with prepared demo accounts.
"""

import streamlit as st

from src.ui_components import hero, role_card_body

ROLE_CARDS = [
    ("CITIZEN", "Citizen", "person",
     "Find welfare schemes, check whether you may qualify, apply, and fix problems "
     "with your application. Sign up or sign in."),
    ("CASE_WORKER", "Case Worker", "manage_search",
     "Investigate stalled applications, inspect documents and evidence, and prepare "
     "recovery steps."),
    ("SUPERVISOR", "Supervisor", "fact_check",
     "Review recommendations, watch overdue and escalated cases, record decisions and check system status."),
]


def enter_role(role: str) -> None:
    """Button action: open the workspace for this role."""
    st.session_state["portal"] = role
    st.session_state["entered"] = True


def render_landing() -> None:
    st.markdown('<div class="brand" style="margin-bottom:.4rem"><span class="brand-mark">WR</span>'
                '<div><div class="brand-name" style="color:#142B4A">Welfare Recovery</div>'
                '<div class="brand-sub" style="color:#64748B">Application &amp; recovery assistant'
                '</div></div></div>', unsafe_allow_html=True)
    hero("Demonstration platform · synthetic data only",
         "Stalled welfare applications, recovered.",
         "Many welfare applications stop moving for reasons nobody wrote down: a blurred "
         "document, a mismatched name, a missing signature. This platform finds why an "
         "application is stuck, shows who has to act, and helps people fix it, with "
         "clear rules checked by software and every decision made by a person.",
         ["Finds why an application is stuck", "Shows who must act next",
          "AI assists, people decide"])

    st.markdown("### Choose how you want to enter")
    for column, (role, title, symbol, text) in zip(st.columns(len(ROLE_CARDS)), ROLE_CARDS):
        with column, st.container(border=True, key=f"role_card_{role}"):
            role_card_body(symbol, title, text)
            if role == "CITIZEN":
                st.caption("Sign up for a new account or sign in with your mobile number "
                           "or email.")
            else:
                st.caption("Staff sign-in with your account. Staff do not register themselves.")
            st.button(f"Enter as {title}", key=f"enter_{role}", type="primary",
                      width="stretch", on_click=enter_role, args=(role,))

    st.divider()
    one, two, three = st.columns(3)
    one.markdown("**1 · Detect**  \nPython rules compare the application, its documents and "
                 "its stage history.")
    two.markdown("**2 · Investigate**  \nCase workers review evidence. AI can summarise and "
                 "suggest, and is always labelled.")
    three.markdown("**3 · Decide**  \nSupervisors approve, reject or return. Every decision "
                   "is recorded with a reason.")
    st.caption("All people, applications and documents in this demo are fictional.")
