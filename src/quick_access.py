"""Quick Access cards on the sign-in pages: one-click choice of a fictional sample account (demo mode only).

What a card does
  * "Use sample account" CHOOSES an account: it fills the login box and opens that role's sign-in
    page if needed. It never signs anyone in; the person still presses "Sign in".
  * The password is never put in a form field, the page or the browser. When the person presses
    "Sign in" with the chosen login still in the box and the password box empty, the server looks
    up the published sample password (src/demo_login.demo_password: demo mode only, accounts
    flagged is_demo, and only while they still use that password) and passes it to auth.sign_in.
  * auth.sign_in does the rest exactly as for a typed password: role check, rate limit, lockout
    after repeated failures, demo accounts refused in production, and the audit entries.

Production mode (src/app_mode.py): no cards, no picker and no sample password is ever looked up,
so a sample login typed by hand is refused like any wrong password. All sample data is fictional.
"""

import sqlite3

import streamlit as st

from src import app_mode, demo_login
from src.display_names import clean
from src.ui_components import e

ROLE_ORDER = demo_login.ROLE_ORDER
FIELDS = {"CITIZEN": ("si_login", "si_password"),
          "CASE_WORKER": ("staff_login_CASE_WORKER", "staff_password_CASE_WORKER"),
          "SUPERVISOR": ("staff_login_SUPERVISOR", "staff_password_SUPERVISOR")}
CARDS = {
    "CITIZEN": ("person", "Citizen", "Explore schemes, check eligibility, apply and track an application."),
    "CASE_WORKER": ("manage_search", "Case Worker", "Work the assigned queue, review documents and recover stalled cases."),
    "SUPERVISOR": ("fact_check", "Supervisor", "Monitor every case, approve proposed actions and read the audit log."),
}
CHOSEN_KEY = "quick_access_chosen"  # {role: login} chosen with a card or the sample-account list

QA_CSS = """<style>
.st-key-qa_panel { border:1px solid var(--border, #DCE5F2); border-radius:18px; padding:1rem 1.1rem .9rem;
  background:var(--surface-2, var(--glass, rgba(255,255,255,.6))); margin:.4rem 0 1rem; }
.qa-head { display:flex; flex-wrap:wrap; align-items:center; gap:.5rem; }
.qa-title { font-weight:700; font-size:1rem; color:var(--heading, var(--forest-deep, #142B4A)); }
.qa-tag { display:inline-flex; align-items:center; gap:.25rem; font-size:.72rem; font-weight:700; letter-spacing:.03em;
  text-transform:uppercase; border-radius:999px; padding:.12rem .55rem;
  background:var(--warning-soft, #FEF3C7); color:var(--warning, #92400E); border:1px solid color-mix(in srgb, var(--warning, #92400E) 25%, transparent); }
.qa-tag.sim { background:var(--info-soft, #E0F2FE); color:var(--info, #075985);
  border-color:color-mix(in srgb, var(--info, #075985) 25%, transparent); }
.qa-note { color:var(--muted, var(--stone, #64748B)); font-size:.8rem; line-height:1.45; margin:.35rem 0 .7rem; }
.stApp [class*="st-key-qa_card_"] { background:var(--surface, var(--glass-strong, #FFFFFF)); border-radius:14px;
  padding:.65rem .8rem !important; transition:box-shadow .18s ease, transform .18s ease, border-color .18s ease; }
.stApp [class*="st-key-qa_card_"]:hover { transform:translateY(-1px);
  box-shadow:0 8px 20px rgba(15,23,42,.12); border-color:var(--primary, var(--forest, #2563EB)) !important; }
.stApp [class*="st-key-qa_card_"]:has(.qa-card.here) { border:1.5px solid var(--primary, var(--forest, #2563EB)) !important; }
.qa-card { display:flex; gap:.75rem; align-items:center; padding:.15rem 0 .2rem; }
.qa-card .qa-main { min-width:0; }
.qa-card .qa-ico { flex:none; font-family:'Material Symbols Rounded'; font-size:1.3rem; width:2.4rem; height:2.4rem; border-radius:12px;
  display:inline-flex; align-items:center; justify-content:center;
  background:var(--primary-soft, #DBEAFE); color:var(--primary-ink, var(--forest, #1E40AF)); }
.qa-card .qa-role { font-weight:700; color:var(--heading, var(--forest-deep, #142B4A)); line-height:1.25; }
.qa-card .qa-text { color:var(--muted, var(--stone, #64748B)); font-size:.78rem; line-height:1.35; }
.qa-card .qa-who { font-size:.76rem; color:var(--text-2, var(--charcoal, #334155)); font-weight:600; margin-top:.15rem; line-height:1.5;
  white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.qa-card .qa-login { font-weight:400; color:var(--muted, var(--stone, #64748B)); }
.qa-card .qa-here { font-size:.66rem; font-weight:700; color:var(--primary, var(--forest, #2563EB)); text-transform:uppercase;
  letter-spacing:.05em; margin-left:.5rem; padding:.05rem .4rem; border-radius:999px; background:var(--primary-soft, #DBEAFE); }
.stApp [class*="st-key-qa_use_"] button { min-height:2.4rem; white-space:nowrap; }
.qa-chosen { display:flex; gap:.55rem; align-items:flex-start; border-radius:12px; padding:.6rem .75rem; margin:.2rem 0 .6rem;
  background:var(--primary-soft, #DBEAFE); color:var(--text, #172B4D); font-size:.84rem; line-height:1.4; }
.qa-chosen i { font-family:'Material Symbols Rounded'; font-style:normal; font-size:1.15rem;
  color:var(--primary-ink, var(--forest, #1E40AF)); }
</style>"""


def masked(login: str) -> str:
    """A login as shown on a card: a sample mobile number is partly hidden, a staff email is not."""
    if "@" in login or len(login) < 6:
        return login
    return f"{login[:2]}{'•' * (len(login) - 4)}{login[-2:]}"


def chosen(role: str) -> str | None:
    return st.session_state.get(CHOSEN_KEY, {}).get(role)


def _remember(role: str, login: str | None) -> None:
    picks = dict(st.session_state.get(CHOSEN_KEY, {}))
    if login:
        picks[role] = login
    else:
        picks.pop(role, None)
    st.session_state[CHOSEN_KEY] = picks


def choose(role: str, login: str, current_role: str | None = None) -> None:
    """Button callback: fill the login box of `role` and open that role's sign-in page. No sign-in."""
    if not app_mode.is_demo():  # checked again on the server at the moment of the click
        return
    login_key, password_key = FIELDS[role]
    st.session_state[login_key] = login
    st.session_state[password_key] = ""  # the password never goes into the form
    st.session_state[f"demo_pick_{role}"] = login
    _remember(role, login)
    if current_role != role:
        st.session_state["entered"], st.session_state["portal"] = True, role


def clear(role: str) -> None:
    login_key, password_key = FIELDS[role]
    st.session_state[login_key] = st.session_state[password_key] = ""
    st.session_state[f"demo_pick_{role}"] = None
    _remember(role, None)


def password_for_sign_in(db: sqlite3.Connection, role: str, login: str, typed: str) -> str:
    """The password to check: what was typed, or, for a chosen sample account with an empty password
    box, the published sample password looked up on the server (demo mode only, else empty)."""
    if typed or not login:
        return typed
    pick = chosen(role)
    if pick and login.strip() == pick:
        return demo_login.demo_password(db, role, pick) or ""
    return typed


def render_cards(db: sqlite3.Connection, current_role: str) -> None:
    """The Quick Access panel: three role cards, plus a choice of sample citizen. Demo mode only."""
    if not app_mode.is_demo():
        return
    accounts = {role: demo_login.demo_accounts(db, role) for role in ROLE_ORDER}
    if not any(accounts.values()):
        return
    st.markdown(QA_CSS, unsafe_allow_html=True)
    with st.container(key="qa_panel"):
        st.markdown('<div class="qa-head"><span class="qa-title">Quick access</span>'
                    '<span class="qa-tag">Sample accounts</span><span class="qa-tag sim">Simulated data</span></div>'
                    '<div class="qa-note">For demonstrations only. These fictional accounts work only in demo mode '
                    'and see only the synthetic sample records. Choosing one fills the login; its password stays on '
                    'the server and is never shown. You still press <b>Sign in</b>.</div>', unsafe_allow_html=True)
        for role in ROLE_ORDER:
            options = accounts[role]
            if not options:
                continue
            pick = chosen(role) if chosen(role) in {a["login"] for a in options} else options[0]["login"]
            name = next(a["name"] for a in options if a["login"] == pick)
            icon, title, text = CARDS[role]
            here = role == current_role
            with st.container(border=True, key=f"qa_card_{role}"):
                info, action = st.columns([3.4, 1.1], vertical_alignment="center")
                info.markdown(f'<div class="qa-card{" here" if here else ""}">'
                              f'<span class="qa-ico" aria-hidden="true">{icon}</span><div class="qa-main">'
                              f'<div class="qa-role">{e(title)}{"<span class=qa-here>This page</span>" if here else ""}</div>'
                              f'<div class="qa-text">{e(text)}</div>'
                              f'<div class="qa-who">{e(clean(name))} · <span class="qa-login">{e(masked(pick))}</span></div>'
                              f'</div></div>', unsafe_allow_html=True)
                action.button("Select", key=f"qa_use_{role}", width="stretch",
                              type="primary" if here else "secondary", icon=":material/badge:",
                              on_click=choose, args=(role, pick, current_role),
                              help=f"Fills the {title} sign-in with a fictional sample account. Does not sign you in.")
        _sample_picker(accounts[current_role], current_role)


def _sample_picker(options: list[dict], role: str) -> None:
    """Choose which sample account of this role (several citizens exist). Never fills a password."""
    if len(options) < 2:
        return
    names = {a["login"]: a["name"] for a in options}
    key = f"demo_pick_{role}"
    if st.session_state.get(key) not in names:
        st.session_state[key] = None

    def picked() -> None:
        login = st.session_state.get(key)
        if login:
            choose(role, login, role)
        else:
            clear(role)

    st.selectbox("Other sample citizens" if role == "CITIZEN" else "Other sample accounts", list(names), key=key,
                 on_change=picked, index=None, placeholder="Choose another fictional sample account",
                 format_func=lambda v: f"{clean(names[v])} · {masked(v)}",
                 help="Fictional sample accounts for demonstrations. Choosing one fills the login only.")


def chosen_notice(role: str, login_now: str) -> None:
    """Inside the sign-in form: say that a sample account is chosen and that the password is held on the server."""
    pick = chosen(role)
    if not (app_mode.is_demo() and pick and (login_now or "").strip() == pick):
        return
    st.markdown('<div class="qa-chosen"><i aria-hidden="true">verified_user</i><div><b>Sample account chosen.</b> '
                'Its password is kept on the server and is not shown. Press <b>Sign in</b> to continue, '
                'or type your own login and password instead.</div></div>', unsafe_allow_html=True)


def render_clear(role: str) -> None:
    """Below the form: forget the chosen sample account."""
    if app_mode.is_demo() and chosen(role):
        st.button("Clear sample account", key=f"qa_clear_{role}", type="tertiary", icon=":material/close:",
                  on_click=clear, args=(role,))

