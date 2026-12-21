"""The shared look of the sign-in pages: a branded panel for the chosen role and the form beside it.

Only presentation lives here. Signing in, registering, rate limiting and the demo pickers stay in
src/citizen_auth_pages.py and src/staff_auth_pages.py, unchanged. The role switch only changes which
sign-in page is shown (the same as going back and choosing another role on the landing page).
"""

from contextlib import contextmanager

import streamlit as st

from src.ui import theme_toggle
from src.ui_components import e

ROLES = {"CITIZEN": "Citizen", "CASE_WORKER": "Case Worker", "SUPERVISOR": "Supervisor"}

ROLE_COPY = {
    "CITIZEN": ("person", "Citizen portal", "Your welfare applications, in one place.",
                "Find the right scheme, check whether you may qualify, apply once and follow every step.",
                ["Browse schemes and their documents", "Check eligibility in minutes",
                 "Upload documents and see problems straight away", "Track progress and answer requests"]),
    "CASE_WORKER": ("manage_search", "Case worker workspace", "Recover stalled applications, faster.",
                    "Your assigned queue, document reviews and recovery actions, with every step recorded.",
                    ["Assigned cases with priorities", "Documents that need a person",
                     "Correction requests and case notes", "AI drafts you review before use"]),
    "SUPERVISOR": ("fact_check", "Supervisor workspace", "Oversight with a full audit trail.",
                   "Review recommendations and escalations, decide with reasons and watch delays across schemes.",
                   ["Pending reviews and evidence", "Assign cases to case workers",
                    "Workload and delay monitoring", "Append-only audit log"]),
}

AUTH_CSS = """<style>
.block-container { max-width:1180px !important; padding-top:1.4rem !important; }
.st-key-auth_panel { min-height:640px; border-radius:24px; padding:2.2rem 2.2rem 1.8rem !important; position:relative; overflow:hidden;
  background:radial-gradient(520px 320px at 100% 0%, rgba(45,212,191,.28), transparent 60%),
             radial-gradient(420px 320px at 0% 100%, rgba(56,189,248,.18), transparent 60%),
             linear-gradient(160deg, #050F24 0%, #082036 50%, #0B3F45 100%);
  box-shadow:0 24px 60px rgba(7,26,51,.3); border:1px solid rgba(94,234,212,.14); }
.st-key-auth_panel::before { content:""; position:absolute; inset:0; pointer-events:none; opacity:.45;
  background-image:linear-gradient(rgba(148,163,184,.07) 1px, transparent 1px), linear-gradient(90deg, rgba(148,163,184,.07) 1px, transparent 1px);
  background-size:44px 44px; mask-image:linear-gradient(180deg, #000, transparent 85%); -webkit-mask-image:linear-gradient(180deg, #000, transparent 85%); }
.st-key-auth_panel * { color:#DCE6F2; }
.st-key-auth_panel .brand-name { color:#FFFFFF !important; } .st-key-auth_panel .brand-sub { color:#8FB3C7 !important; opacity:1; }
.auth-ico { display:inline-flex; align-items:center; justify-content:center; width:3.2rem; height:3.2rem; border-radius:16px;
  background:rgba(45,212,191,.14); border:1px solid rgba(45,212,191,.35); font-family:'Material Symbols Rounded'; font-size:1.7rem;
  color:#5EEAD4 !important; margin:2.2rem 0 1rem; }
.auth-eyebrow { font-size:.74rem; font-weight:700; letter-spacing:.14em; text-transform:uppercase; color:#5EEAD4 !important; }
.auth-h { font-family:var(--font-heading); font-size:2.1rem; font-weight:800; line-height:1.12; letter-spacing:-.03em;
  color:#FFFFFF !important; margin:.4rem 0 .7rem; }
.auth-p { color:#B9CBDD !important; font-size:1rem; line-height:1.6; margin-bottom:1.3rem; }
.auth-list { list-style:none; padding:0; margin:0; }
.auth-list li { display:flex; gap:.6rem; align-items:center; padding:.42rem 0; font-size:.92rem; color:#DCE6F2 !important; }
.auth-list li::before { content:"check_circle"; font-family:'Material Symbols Rounded'; color:#2DD4BF; font-size:1.15rem; }
.auth-note { margin-top:2rem; padding-top:1rem; border-top:1px solid rgba(148,163,184,.18); font-size:.8rem; color:#8FA6BF !important; }
.st-key-auth_card { padding:.4rem .4rem 0 1rem !important; }
.st-key-auth_card [data-testid="stForm"] { padding:1.3rem 1.3rem .6rem; border-radius:18px !important; }
.st-key-auth_card h1 { font-size:2rem !important; margin-top:.4rem; }
.st-key-auth_top { margin-bottom:.4rem; }
@media (max-width: 900px) {
  .st-key-auth_panel { min-height:auto; padding:1.5rem 1.4rem !important; }
  .auth-ico { margin-top:1rem; } .auth-list, .auth-note { display:none; }
  .auth-h { font-size:1.6rem; }
  .st-key-auth_card { padding:0 !important; }
}
</style>"""


def _switch_role() -> None:
    chosen = st.session_state.get("auth_role_switch")
    wanted = next((code for code, name in ROLES.items() if name == chosen), None)
    if wanted:
        st.session_state["portal"] = wanted


def _panel(role: str) -> None:
    icon, eyebrow, headline, text, bullets = ROLE_COPY[role]
    with st.container(key="auth_panel"):
        st.markdown(
            '<div class="brand"><span class="brand-mark">WR</span><div><div class="brand-name">Welfare Recovery</div>'
            '<div class="brand-sub">Eligibility &amp; Recovery Agent</div></div></div>'
            f'<span class="auth-ico" aria-hidden="true">{e(icon)}</span>'
            f'<div class="auth-eyebrow">{e(eyebrow)}</div><div class="auth-h">{e(headline)}</div>'
            f'<div class="auth-p">{e(text)}</div>'
            '<ul class="auth-list">' + "".join(f"<li>{e(b)}</li>" for b in bullets) + '</ul>'
            '<div class="auth-note">All schemes, people and documents here are fictional sample data.</div>',
            unsafe_allow_html=True)


@contextmanager
def auth_shell(role: str, leave):
    """Draw the role panel and the top of the form card; the caller fills the form inside."""
    st.markdown(AUTH_CSS, unsafe_allow_html=True)
    panel, card = st.columns([1, 1.08], gap="large")
    with panel:
        _panel(role)
    with card, st.container(key="auth_card"):
        with st.container(key="auth_top"):
            back, _, theme = st.columns([1.3, 1, 1.25], vertical_alignment="center")
            back.button("Back to home", key="auth_back", icon=":material/arrow_back:", type="tertiary", on_click=leave)
            with theme:
                theme_toggle("auth", stretch=True)
        st.session_state["auth_role_switch"] = ROLES[role]  # always shows the page's role, also after "Back to home"
        st.segmented_control("Sign in as", list(ROLES.values()), key="auth_role_switch",
                             on_change=_switch_role, width="stretch",
                             help="Choose your role. Staff accounts are created by the department.")
        yield
