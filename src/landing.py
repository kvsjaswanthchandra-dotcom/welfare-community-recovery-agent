"""The public landing page: what the service is, how recovery works, and one entry per role.

Entering sets the role in session state; app.py then shows that role's sign-in and workspace.
Citizens sign up or sign in. Staff sign in with accounts created for them.
All HTML here is static text written in this file (no user input), drawn with st.markdown.
"""

import streamlit as st

from src.ui_components import role_card_body

ROLE_CARDS = [
    ("CITIZEN", "Citizen", "person",
     "Find welfare schemes, check whether you may qualify, apply, upload documents and fix "
     "problems with your application."),
    ("CASE_WORKER", "Case Worker", "manage_search",
     "Work through your assigned queue, review documents that need a person, request "
     "corrections and prepare recovery steps."),
    ("SUPERVISOR", "Supervisor", "fact_check",
     "Review recommendations and escalations, record decisions with reasons and watch "
     "delays across schemes."),
]

LANDING_CSS = """
<style>
.block-container { max-width:1180px; padding-top:1.2rem; }
.lp-top { display:flex; align-items:center; justify-content:space-between; gap:1rem; flex-wrap:wrap;
  padding:.2rem .2rem 1rem; }
.lp-top .brand { margin:0; }
.lp-top .brand-name { color:#142B4A; font-size:1.12rem; }
.lp-top .brand-sub { color:#64748B; opacity:1; }
.lp-links { display:flex; gap:1.4rem; font-size:.9rem; }
.lp-links a { color:#334155 !important; text-decoration:none; font-weight:500; }
.lp-links a:hover { color:#2563EB !important; }
.st-key-lp_hero { background:radial-gradient(circle at 85% 15%, rgba(56,189,248,.35), transparent 40%),
  linear-gradient(135deg,#0F2347 0%,#173A7A 55%,#2563EB 100%); border-radius:24px;
  padding:3rem 2.6rem 2.6rem; box-shadow:0 24px 60px rgba(20,43,74,.28); overflow:hidden; }
.st-key-lp_hero * { color:#F8FBFF; }
.lp-eyebrow { display:inline-flex; align-items:center; gap:.45rem; background:rgba(255,255,255,.12);
  border:1px solid rgba(255,255,255,.22); border-radius:999px; padding:.3rem .85rem; font-size:.78rem;
  font-weight:600; letter-spacing:.06em; text-transform:uppercase; }
.lp-eyebrow .dot { width:.5rem; height:.5rem; border-radius:50%; background:#38BDF8; display:inline-block; }
.lp-h1 { font-size:3rem; line-height:1.08; font-weight:700; letter-spacing:-.025em; margin:1.1rem 0 1rem;
  color:#FFFFFF !important; }
.lp-h1 em { font-style:normal; color:#7DD3FC !important; }
.lp-lead { font-size:1.12rem; line-height:1.6; color:#DCE8FB !important; max-width:34rem; margin-bottom:1.4rem; }
.st-key-lp_hero .stButton button { min-height:3rem; padding:0 1.3rem; font-weight:600; border-radius:10px; }
.st-key-lp_hero button[data-testid="stBaseButton-primary"] { background:#FFFFFF !important;
  border-color:#FFFFFF !important; }
.st-key-lp_hero button[data-testid="stBaseButton-primary"] * { color:#142B4A !important; }
.st-key-lp_hero button[data-testid="stBaseButton-primary"]:hover { background:#E0ECFF !important; }
.st-key-lp_hero button[data-testid="stBaseButton-secondary"] { background:rgba(255,255,255,.06) !important;
  border:1px solid rgba(255,255,255,.45) !important; }
.st-key-lp_hero button[data-testid="stBaseButton-secondary"]:hover { background:rgba(255,255,255,.16) !important; }
.lp-assure { display:flex; flex-wrap:wrap; gap:1.2rem; margin-top:1.3rem; font-size:.86rem; color:#C7D7F2 !important; }
.lp-assure span.i { font-family:'Material Symbols Rounded'; font-size:1.1rem; vertical-align:-.2rem;
  margin-right:.3rem; color:#7DD3FC !important; }
.lp-art svg { width:100%; height:auto; display:block; filter:drop-shadow(0 18px 40px rgba(0,0,0,.25)); }
.lp-strip { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:1rem; margin:1.6rem 0 .4rem; }
.lp-strip div { background:#FFFFFF; border:1px solid #D7E4F8; border-radius:14px; padding:1rem 1.1rem; }
.lp-strip b { display:block; color:#142B4A; font-size:.98rem; margin-bottom:.15rem; }
.lp-strip span { color:#64748B; font-size:.84rem; line-height:1.45; }
.lp-section { margin:3.2rem 0 1.2rem; }
.lp-kicker { color:#2563EB; font-size:.78rem; font-weight:700; letter-spacing:.12em; text-transform:uppercase; }
.lp-h2 { font-size:2rem; font-weight:700; color:#142B4A; letter-spacing:-.02em; margin:.35rem 0 .5rem; line-height:1.2; }
.lp-sub { color:#526079; font-size:1.02rem; line-height:1.6; max-width:44rem; }
.lp-steps { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:1rem; margin-top:1.4rem;
  counter-reset:step; }
.lp-step { position:relative; background:#FFFFFF; border:1px solid #D7E4F8; border-radius:16px; padding:1.3rem 1.2rem; }
.lp-step .n { position:absolute; top:1rem; right:1.1rem; font-weight:700; font-size:.8rem; color:#94A3B8; }
.lp-ico { display:inline-flex; align-items:center; justify-content:center; width:2.8rem; height:2.8rem;
  border-radius:12px; background:#E0ECFF; color:#2563EB; font-family:'Material Symbols Rounded'; font-size:1.5rem;
  margin-bottom:.8rem; }
.lp-step h4, .lp-feat h4, .lp-out h4 { margin:0 0 .35rem; font-size:1.02rem; font-weight:650; color:#142B4A; }
.lp-step p, .lp-feat p, .lp-out p { margin:0; color:#526079; font-size:.9rem; line-height:1.55; }
.lp-outs { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:1rem; margin-top:1.4rem; }
.lp-out { background:#FFFFFF; border:1px solid #D7E4F8; border-radius:16px; padding:1.3rem 1.2rem; border-top:5px solid; }
.lp-out.ok { border-top-color:#16A34A; } .lp-out.ok .lp-ico { background:#DCFCE7; color:#15803D; }
.lp-out.fix { border-top-color:#D64545; } .lp-out.fix .lp-ico { background:#FDE2E2; color:#B42323; }
.lp-out.rev { border-top-color:#D98E04; } .lp-out.rev .lp-ico { background:#FEF0CC; color:#9A6400; }
.lp-feats { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:1rem; margin-top:1.4rem; }
.lp-feat { background:#FFFFFF; border:1px solid #D7E4F8; border-radius:16px; padding:1.3rem 1.2rem; }
.lp-principle { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:0; margin-top:1.4rem;
  border-radius:18px; overflow:hidden; border:1px solid #D7E4F8; }
.lp-principle div { padding:1.4rem 1.3rem; background:#FFFFFF; }
.lp-principle div + div { border-left:1px solid #D7E4F8; }
.lp-principle b { display:block; font-size:1.15rem; color:#142B4A; margin-bottom:.3rem; }
.lp-principle .tag { font-size:.72rem; font-weight:700; letter-spacing:.1em; text-transform:uppercase; }
.lp-principle .rule .tag { color:#2563EB; } .lp-principle .ai .tag { color:#5B4B8A; }
.lp-principle .human .tag { color:#9A6400; }
.lp-principle p { margin:0; color:#526079; font-size:.9rem; line-height:1.55; }
[class*="st-key-role_card_"] { background:#FFFFFF; border-radius:16px !important; }
.st-key-lp_cta { background:linear-gradient(135deg,#142B4A,#2563EB); border-radius:20px; padding:2rem 2.2rem;
  margin-top:2.6rem; }
.st-key-lp_cta * { color:#FFFFFF; }
.st-key-lp_cta button[data-testid="stBaseButton-primary"] { background:#FFFFFF !important; border-color:#FFFFFF !important;
  min-height:2.9rem; font-weight:600; }
.st-key-lp_cta button[data-testid="stBaseButton-primary"] * { color:#142B4A !important; }
.lp-cta-t { font-size:1.55rem !important; font-weight:700; margin:0 0 .35rem; line-height:1.25; }
.lp-cta-p { margin:0; color:#DCE8FB !important; }
.lp-foot { display:flex; justify-content:space-between; flex-wrap:wrap; gap:.6rem; color:#64748B; font-size:.8rem;
  border-top:1px solid #D7E4F8; margin-top:2.4rem; padding:1.1rem .2rem .4rem; }
@media (max-width: 900px) {
  .lp-steps, .lp-feats { grid-template-columns:repeat(2,minmax(0,1fr)); }
  .lp-strip { grid-template-columns:repeat(2,minmax(0,1fr)); }
  .lp-h1 { font-size:2.4rem; }
}
@media (max-width: 640px) {
  .st-key-lp_hero { padding:1.8rem 1.3rem; border-radius:18px; }
  .lp-h1 { font-size:2rem; }
  .lp-links { display:none; }
  .lp-steps, .lp-feats, .lp-outs, .lp-principle, .lp-strip { grid-template-columns:1fr; }
  .lp-principle div + div { border-left:none; border-top:1px solid #D7E4F8; }
  .lp-h2 { font-size:1.6rem; }
}
</style>
"""

# A simple illustration: an application card being checked, with three outcome chips.
HERO_ART = (
    '<div class="lp-art"><svg viewBox="0 0 420 360" xmlns="http://www.w3.org/2000/svg" role="img" '
    'aria-label="An application form with checked documents">'
    '<rect x="70" y="30" width="250" height="300" rx="22" fill="#FFFFFF"/>'
    '<rect x="70" y="30" width="250" height="62" rx="22" fill="#E0ECFF"/>'
    '<rect x="70" y="70" width="250" height="22" fill="#E0ECFF"/>'
    '<circle cx="108" cy="61" r="17" fill="#2563EB"/>'
    '<path d="M100 61l6 6 11-12" stroke="#fff" stroke-width="4" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
    '<rect x="136" y="50" width="120" height="10" rx="5" fill="#142B4A"/>'
    '<rect x="136" y="66" width="80" height="8" rx="4" fill="#94A3B8"/>'
    '<g font-family="Inter,Segoe UI,sans-serif" font-size="13" font-weight="600">'
    '<rect x="94" y="114" width="202" height="46" rx="12" fill="#F1F7FF" stroke="#D7E4F8"/>'
    '<circle cx="117" cy="137" r="10" fill="#16A34A"/>'
    '<path d="M112 137l4 4 7-8" stroke="#fff" stroke-width="2.6" fill="none" stroke-linecap="round"/>'
    '<text x="136" y="142" fill="#142B4A">Identity card</text>'
    '<rect x="94" y="172" width="202" height="46" rx="12" fill="#F1F7FF" stroke="#D7E4F8"/>'
    '<circle cx="117" cy="195" r="10" fill="#D64545"/>'
    '<path d="M113 191l8 8M121 191l-8 8" stroke="#fff" stroke-width="2.6" stroke-linecap="round"/>'
    '<text x="136" y="200" fill="#142B4A">Land record</text>'
    '<rect x="94" y="230" width="202" height="46" rx="12" fill="#F1F7FF" stroke="#D7E4F8"/>'
    '<circle cx="117" cy="253" r="10" fill="#D98E04"/>'
    '<path d="M117 248v6M117 258v.5" stroke="#fff" stroke-width="2.6" stroke-linecap="round"/>'
    '<text x="136" y="258" fill="#142B4A">Income certificate</text>'
    '</g>'
    '<rect x="94" y="292" width="120" height="14" rx="7" fill="#2563EB"/>'
    '<g font-family="Inter,Segoe UI,sans-serif" font-size="12" font-weight="700">'
    '<rect x="252" y="96" width="150" height="34" rx="17" fill="#DCFCE7"/>'
    '<text x="268" y="118" fill="#15803D">Checks passed</text>'
    '<rect x="0" y="178" width="118" height="34" rx="17" fill="#FDE2E2"/>'
    '<text x="12" y="200" fill="#B42323">Area mismatch</text>'
    '<rect x="238" y="262" width="172" height="34" rx="17" fill="#FEF0CC"/>'
    '<text x="252" y="284" fill="#9A6400">Sent to case worker</text>'
    '</g></svg></div>'
)

STEPS = [
    ("edit_document", "Apply", "Complete your profile, check eligibility and fill one guided form. Drafts save as you go."),
    ("document_scanner", "Instant document check",
     "Each upload is read straight away and compared with what you entered: name, area, dates and type."),
    ("build", "Fix or review",
     "A definite mismatch tells you exactly what to correct. An unclear one goes to a case worker."),
    ("verified", "Decision by a person",
     "Case workers investigate and supervisors decide, each with a recorded reason."),
]

OUTCOMES = [
    ("ok", "check_circle", "Checks passed", "The document matches your application, so you can carry on."),
    ("fix", "error", "Correction needed",
     "A clear mismatch, such as a different land area or the wrong document type. You see what to fix before you submit."),
    ("rev", "person_search", "Sent for manual review",
     "When the software is not sure, for example a name written with initials, a case worker checks it by hand."),
]

FEATURES = [
    ("travel_explore", "Find why it is stuck",
     "Rules compare each application with its documents and stage history and name the exact reason."),
    ("assignment_ind", "Clear next owner", "Every open problem shows who has to act next: you, a case worker or a supervisor."),
    ("translate", "Plain-language help", "AI explains rule results in simple words and is always labelled as AI."),
    ("history", "Full audit trail", "Uploads, replacements, reviews and decisions are recorded with time and reason."),
    ("lock", "Private by design", "Citizens see only their own applications. Staff see only the cases they may work on."),
    ("notifications_active", "Delay alerts", "Applications waiting past their time limit rise to the top of staff queues."),
]


def enter_role(role: str) -> None:
    """Button action: open the sign-in page for this role."""
    st.session_state["portal"] = role
    st.session_state["entered"] = True


def _hero() -> None:
    with st.container(key="lp_hero"):
        text, art = st.columns([1.25, 1], gap="large", vertical_alignment="center")
        with text:
            st.markdown(
                '<span class="lp-eyebrow"><span class="dot"></span>Welfare application &amp; recovery</span>'
                '<div class="lp-h1">Stalled welfare applications, <em>recovered.</em></div>'
                '<div class="lp-lead">Applications often stop moving for small reasons nobody wrote down: '
                'a blurred document, a mismatched name, a missing certificate. This platform finds the '
                'reason, shows who must act, and helps put it right.</div>',
                unsafe_allow_html=True)
            one, two = st.columns(2)
            one.button("Citizen sign-in", key="cta_citizen", type="primary",
                       icon=":material/arrow_forward:", width="stretch", on_click=enter_role,
                       args=("CITIZEN",))
            two.button("Staff sign-in", key="cta_staff", icon=":material/badge:", width="stretch",
                       on_click=enter_role, args=("CASE_WORKER",))
            st.markdown(
                '<div class="lp-assure"><span><span class="i">rule</span>Rules check every case</span>'
                '<span><span class="i">auto_awesome</span>AI explains, never decides</span>'
                '<span><span class="i">how_to_reg</span>People approve</span></div>',
                unsafe_allow_html=True)
        art.markdown(HERO_ART, unsafe_allow_html=True)


def _section(kicker: str, title: str, sub: str, anchor: str) -> None:
    st.markdown(f'<div class="lp-section" id="{anchor}"><div class="lp-kicker">{kicker}</div>'
                f'<div class="lp-h2">{title}</div><div class="lp-sub">{sub}</div></div>',
                unsafe_allow_html=True)


def render_landing() -> None:
    st.markdown(LANDING_CSS, unsafe_allow_html=True)
    st.markdown(
        '<div class="lp-top"><div class="brand"><span class="brand-mark">WR</span><div>'
        '<div class="brand-name">Welfare Recovery</div>'
        '<div class="brand-sub">Application &amp; Recovery Agent</div></div></div>'
        '<nav class="lp-links"><a href="#how-it-works">How it works</a>'
        '<a href="#documents">Document checks</a><a href="#features">Features</a>'
        '<a href="#get-started">Sign in</a></nav></div>', unsafe_allow_html=True)
    _hero()
    st.markdown(
        '<div class="lp-strip">'
        '<div><b>One guided application</b><span>Profile, eligibility, form and documents in one place.</span></div>'
        '<div><b>Checked on upload</b><span>Documents are read and compared the moment they arrive.</span></div>'
        '<div><b>Three clear outcomes</b><span>Passed, needs correction, or sent to a person.</span></div>'
        '<div><b>Every step recorded</b><span>History and reasons for each decision.</span></div>'
        '</div>', unsafe_allow_html=True)

    _section("How it works", "From application to decision, without the guesswork",
             "Each step is checked by fixed rules, so the same application always gets the same result.",
             "how-it-works")
    st.markdown('<div class="lp-steps">' + "".join(
        f'<div class="lp-step"><span class="n">0{i}</span><span class="lp-ico">{icon}</span>'
        f'<h4>{title}</h4><p>{text}</p></div>'
        for i, (icon, title, text) in enumerate(STEPS, start=1)) + '</div>', unsafe_allow_html=True)

    _section("Document verification", "Every document gets one of three clear results",
             "Text is read from PDFs and photos, the document type is identified, and key details are "
             "compared with the application. Definite problems block; uncertain ones go to a person.",
             "documents")
    st.markdown('<div class="lp-outs">' + "".join(
        f'<div class="lp-out {tone}"><span class="lp-ico">{icon}</span><h4>{title}</h4><p>{text}</p></div>'
        for tone, icon, title, text in OUTCOMES) + '</div>', unsafe_allow_html=True)

    st.markdown(
        '<div class="lp-principle">'
        '<div class="rule"><span class="tag">Python rules</span><b>Detect and enforce</b>'
        '<p>Eligibility, document checks and delay limits are fixed rules with written reasons.</p></div>'
        '<div class="ai"><span class="tag">AI</span><b>Assist</b>'
        '<p>Explains results in plain language and drafts messages, grounded in the rule findings.</p></div>'
        '<div class="human"><span class="tag">People</span><b>Review and approve</b>'
        '<p>Case workers and supervisors make every decision and record why.</p></div>'
        '</div>', unsafe_allow_html=True)

    _section("Features", "Built for citizens and the people who serve them",
             "Clear for applicants, focused for staff, and accountable at every step.", "features")
    st.markdown('<div class="lp-feats">' + "".join(
        f'<div class="lp-feat"><span class="lp-ico">{icon}</span><h4>{title}</h4><p>{text}</p></div>'
        for icon, title, text in FEATURES) + '</div>', unsafe_allow_html=True)

    _section("Get started", "Choose how you want to sign in",
             "Citizens can create an account. Staff accounts are created by the department.", "get-started")
    for column, (role, title, symbol, text) in zip(st.columns(len(ROLE_CARDS)), ROLE_CARDS):
        with column, st.container(border=True, key=f"role_card_{role}"):
            role_card_body(symbol, title, text)
            st.caption("Sign up or sign in with your mobile number or email." if role == "CITIZEN"
                       else "Staff sign-in. Staff accounts are not self-registered.")
            st.button(f"Enter as {title}", key=f"enter_{role}", type="primary",
                      width="stretch", on_click=enter_role, args=(role,))

    with st.container(key="lp_cta"):
        words, action = st.columns([2.4, 1], vertical_alignment="center")
        words.markdown('<div class="lp-cta-t">Is your application stuck?</div>'
                       '<p class="lp-cta-p">Sign in to see what is holding it up and what to do next.</p>',
                       unsafe_allow_html=True)
        action.button("Check my application", key="cta_bottom", type="primary", width="stretch",
                      icon=":material/arrow_forward:", on_click=enter_role, args=("CITIZEN",))

    st.markdown('<div class="lp-foot"><span>Welfare Application &amp; Recovery Agent</span>'
                '<span>Schemes, people and documents shown here are fictional sample data, not a '
                'government service.</span></div>', unsafe_allow_html=True)
