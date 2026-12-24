"""The public landing page: a full-screen hero, what the service does, how it works, and one entry
per role.

Entering sets the role in session state; app.py then shows that role's sign-in and workspace.
Citizens sign up or sign in. Staff sign in with accounts created for them.
All HTML here is static text written in this file (no user input), drawn with st.markdown.
The hero is deep navy and teal in both themes; everything below it follows the light or dark theme.
"""

import streamlit as st

from src.ui import theme_toggle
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
/* Full-bleed page: sections set their own side padding. */
[data-testid="stMain"] .block-container { max-width:100% !important; padding:0 0 0 !important; }
[data-testid="stHeader"] { display:none; }
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] { gap:0 !important; }
.st-key-lp_hero, .st-key-lp_body { padding-left:max(1.4rem, calc((100vw - 1240px) / 2)) !important;
  padding-right:max(1.4rem, calc((100vw - 1240px) / 2)) !important; }

/* ---- Hero ---- */
.st-key-lp_hero { position:relative; min-height:100vh; padding-top:1rem; padding-bottom:2.2rem; overflow:hidden;
  background:
    radial-gradient(900px 520px at 85% 8%, rgba(45,212,191,.22), transparent 62%),
    radial-gradient(700px 520px at -5% 100%, rgba(56,189,248,.16), transparent 60%),
    linear-gradient(160deg, #050F24 0%, #082036 45%, #0A3340 78%, #0B3F45 100%); }
.st-key-lp_hero::before { content:""; position:absolute; inset:0; pointer-events:none; opacity:.5;
  background-image:linear-gradient(rgba(148,163,184,.07) 1px, transparent 1px),
                   linear-gradient(90deg, rgba(148,163,184,.07) 1px, transparent 1px);
  background-size:56px 56px; mask-image:radial-gradient(ellipse at 50% 30%, #000 30%, transparent 75%);
  -webkit-mask-image:radial-gradient(ellipse at 50% 30%, #000 30%, transparent 75%); }
.st-key-lp_hero > div { position:relative; }
.st-key-lp_hero, .st-key-lp_hero p, .st-key-lp_hero span, .st-key-lp_hero div { color:#E2ECF6; }

.st-key-lp_nav { padding:.35rem 0 .6rem; border-bottom:1px solid rgba(148,163,184,.14); margin-bottom:.6rem; }
.st-key-lp_nav .brand { margin:0; }
.st-key-lp_nav .brand-name { color:#FFFFFF !important; }
.st-key-lp_nav .brand-sub { color:#8FB3C7 !important; opacity:1; }
.lp-links { display:flex; gap:1.6rem; justify-content:center; font-size:.9rem; }
.lp-links a { color:#B9CBDD !important; text-decoration:none; font-weight:500; transition:color .15s; }
.lp-links a:hover { color:#FFFFFF !important; }
.st-key-lp_hero .stButton button { min-height:2.6rem; border-radius:10px; white-space:nowrap; }
.st-key-lp_hero button[data-testid="stBaseButton-primary"] { background:#2DD4BF !important; border-color:#2DD4BF !important;
  box-shadow:0 8px 26px rgba(45,212,191,.35) !important; }
.st-key-lp_hero button[data-testid="stBaseButton-primary"] * { color:#032B26 !important; }
.st-key-lp_hero button[data-testid="stBaseButton-primary"]:hover { background:#5EEAD4 !important; border-color:#5EEAD4 !important; }
.st-key-lp_hero button[data-testid="stBaseButton-secondary"] { background:rgba(255,255,255,.05) !important;
  border:1px solid rgba(203,213,225,.35) !important; }
.st-key-lp_hero button[data-testid="stBaseButton-secondary"] * { color:#F1F5F9 !important; }
.st-key-lp_hero button[data-testid="stBaseButton-secondary"]:hover { background:rgba(255,255,255,.12) !important;
  border-color:rgba(226,232,240,.6) !important; }
.st-key-lp_hero button[data-testid="stBaseButton-tertiary"] * { color:#DCE6F2 !important; }
.st-key-lp_hero button[data-testid="stBaseButton-tertiary"]:hover { background:rgba(255,255,255,.08) !important; }
.st-key-lp_cta_row .stButton button { min-height:3.1rem; font-size:1rem; padding:0 1.4rem; }

.lp-eyebrow { display:inline-flex; align-items:center; gap:.5rem; background:rgba(45,212,191,.1);
  border:1px solid rgba(45,212,191,.3); border-radius:999px; padding:.32rem .9rem; font-size:.76rem;
  font-weight:600; letter-spacing:.08em; text-transform:uppercase; color:#99F6E4 !important; }
.lp-eyebrow .dot { width:.45rem; height:.45rem; border-radius:50%; background:#2DD4BF; display:inline-block;
  box-shadow:0 0 0 4px rgba(45,212,191,.2); animation:lp-pulse 2.4s ease-in-out infinite; }
@keyframes lp-pulse { 50% { box-shadow:0 0 0 7px rgba(45,212,191,.05); } }
.lp-h1 { font-family:var(--font-heading); font-size:clamp(2.6rem, 5.4vw, 4.4rem); line-height:1.02; font-weight:800;
  letter-spacing:-.035em; margin:1.3rem 0 1.1rem; color:#FFFFFF !important; }
.lp-h1 em { font-style:normal; background:linear-gradient(90deg, #5EEAD4 0%, #38BDF8 100%);
  -webkit-background-clip:text; background-clip:text; color:transparent !important; -webkit-text-fill-color:transparent; }
.lp-lead { font-size:1.14rem; line-height:1.65; color:#B9CBDD !important; max-width:36rem; margin-bottom:1.6rem; }
.lp-lead b { color:#E2ECF6 !important; font-weight:600; }
.lp-assure { display:flex; flex-wrap:wrap; gap:1.3rem; margin-top:1.4rem; font-size:.86rem; }
.lp-assure span { color:#9FB5CA !important; }
.lp-assure .i { font-family:'Material Symbols Rounded'; font-size:1.1rem; vertical-align:-.22rem; margin-right:.3rem; color:#5EEAD4 !important; }
.lp-art { animation:lp-float 7s ease-in-out infinite; }
.lp-art svg { width:100%; height:auto; display:block; filter:drop-shadow(0 30px 60px rgba(0,0,0,.45)); }
@keyframes lp-float { 50% { transform:translateY(-8px); } }
.lp-stats { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:0; margin-top:2.6rem;
  border:1px solid rgba(148,163,184,.16); border-radius:18px; background:rgba(255,255,255,.03);
  backdrop-filter:blur(6px); -webkit-backdrop-filter:blur(6px); }
.lp-stats div { padding:1.1rem 1.3rem; }
.lp-stats div + div { border-left:1px solid rgba(148,163,184,.16); }
.lp-stats b { display:block; font-family:var(--font-heading); color:#FFFFFF !important; font-size:1.5rem; letter-spacing:-.02em; }
.lp-stats span { color:#9FB5CA !important; font-size:.82rem; }

/* ---- Body sections (follow the theme) ---- */
.st-key-lp_body { padding-top:1rem; padding-bottom:1.5rem; }
.lp-section { margin:4.2rem 0 1.5rem; text-align:center; }
.lp-section.left { text-align:left; }
.lp-kicker { display:inline-block; color:var(--primary); font-size:.74rem; font-weight:700; letter-spacing:.14em; text-transform:uppercase; }
.lp-h2 { font-family:var(--font-heading); font-size:clamp(1.7rem, 3vw, 2.35rem); font-weight:800; color:var(--heading);
  letter-spacing:-.03em; margin:.45rem 0 .55rem; line-height:1.15; }
.lp-sub { color:var(--muted); font-size:1.04rem; line-height:1.65; max-width:44rem; margin:0 auto; }
.lp-section.left .lp-sub { margin:0; }
.lp-grid { display:grid; gap:1.1rem; }
.lp-grid.c4 { grid-template-columns:repeat(4,minmax(0,1fr)); }
.lp-grid.c3 { grid-template-columns:repeat(3,minmax(0,1fr)); }
.lp-card { position:relative; background:var(--surface); border:1px solid var(--border); border-radius:18px;
  padding:1.45rem 1.35rem 1.35rem; box-shadow:var(--shadow); transition:transform .22s ease, box-shadow .22s ease, border-color .22s ease; }
.lp-card:hover { transform:translateY(-4px); box-shadow:var(--shadow-hover); border-color:color-mix(in srgb, var(--primary) 35%, var(--border)); }
.lp-ico { display:inline-flex; align-items:center; justify-content:center; width:2.9rem; height:2.9rem;
  border-radius:13px; background:var(--primary-soft); color:var(--primary-ink) !important; font-family:'Material Symbols Rounded';
  font-size:1.55rem; margin-bottom:1rem; }
.lp-card h4 { margin:0 0 .4rem; font-family:var(--font-heading); font-size:1.06rem; font-weight:700; color:var(--heading); letter-spacing:-.01em; }
.lp-card p { margin:0; color:var(--muted); font-size:.91rem; line-height:1.6; }
.lp-card ul { margin:.8rem 0 0; padding:0; list-style:none; }
.lp-card li { font-size:.84rem; color:var(--text-2); padding:.22rem 0; display:flex; gap:.45rem; align-items:flex-start; }
.lp-card li::before { content:"check"; font-family:'Material Symbols Rounded'; color:var(--primary); font-size:1rem; line-height:1.25; }
.lp-step .n { position:absolute; top:1.1rem; right:1.2rem; font-family:var(--font-heading); font-weight:800; font-size:.85rem;
  color:var(--border-strong); }
.lp-out { border-top:4px solid; }
.lp-out.ok { border-top-color:var(--success); } .lp-out.ok .lp-ico { background:var(--success-soft); color:var(--success) !important; }
.lp-out.fix { border-top-color:var(--danger); } .lp-out.fix .lp-ico { background:var(--danger-soft); color:var(--danger) !important; }
.lp-out.rev { border-top-color:var(--warning); } .lp-out.rev .lp-ico { background:var(--warning-soft); color:var(--warning) !important; }
.lp-principle { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); margin-top:1.2rem; border-radius:18px;
  overflow:hidden; border:1px solid var(--border); background:var(--surface); box-shadow:var(--shadow); }
.lp-principle div { padding:1.35rem 1.4rem; }
.lp-principle div + div { border-left:1px solid var(--border); }
.lp-principle b { display:block; font-family:var(--font-heading); font-size:1.1rem; color:var(--heading); margin:.2rem 0 .3rem; }
.lp-principle .tag { font-size:.7rem; font-weight:700; letter-spacing:.12em; text-transform:uppercase; }
.lp-principle .rule .tag { color:var(--primary); } .lp-principle .ai .tag { color:var(--ai); }
.lp-principle .human .tag { color:var(--warning); }
.lp-principle p { margin:0; color:var(--muted); font-size:.9rem; line-height:1.55; }
[class*="st-key-role_card_"] { padding:1.4rem 1.3rem 1.2rem !important; }
.lp-card h4, .lp-card p { padding:0 !important; }

.st-key-lp_cta { margin-top:4rem; border-radius:24px; padding:2.4rem 2.6rem !important; overflow:hidden; position:relative;
  background:radial-gradient(600px 300px at 90% 0%, rgba(45,212,191,.3), transparent 60%),
             linear-gradient(120deg, #071A33 0%, #0A2E45 55%, #0D4D57 100%); box-shadow:0 24px 60px rgba(7,26,51,.3); }
.st-key-lp_cta p, .st-key-lp_cta div { color:#C7D8E8; }
.lp-cta-t { font-family:var(--font-heading); font-size:1.75rem !important; font-weight:800; margin:0 0 .4rem; line-height:1.2;
  color:#FFFFFF !important; letter-spacing:-.02em; }
.st-key-lp_cta button[data-testid="stBaseButton-primary"] { background:#2DD4BF !important; border-color:#2DD4BF !important; min-height:3rem; }
.st-key-lp_cta button[data-testid="stBaseButton-primary"] * { color:#032B26 !important; }

.lp-foot { display:grid; grid-template-columns:1.6fr 1fr 1fr 1fr; gap:2rem; margin-top:4rem; padding:2.4rem 0 1.6rem;
  border-top:1px solid var(--border); }
.lp-foot h5 { font-family:var(--font-heading); font-size:.8rem; letter-spacing:.1em; text-transform:uppercase; color:var(--heading);
  margin:0 0 .8rem; }
.lp-foot p, .lp-foot li { color:var(--muted); font-size:.86rem; line-height:1.6; margin:0; }
.lp-foot ul { list-style:none; padding:0; margin:0; }
.lp-foot li { padding:.18rem 0; }
.lp-foot .brand { margin-bottom:.8rem; }
.lp-foot .brand-name { color:var(--heading); }
.lp-foot .brand-sub { color:var(--muted); opacity:1; }
.lp-legal { display:flex; justify-content:space-between; flex-wrap:wrap; gap:.6rem; border-top:1px solid var(--border);
  padding:1.1rem 0 1.6rem; color:var(--muted); font-size:.78rem; }

@media (max-width: 1000px) {
  .lp-grid.c4 { grid-template-columns:repeat(2,minmax(0,1fr)); }
  .lp-stats { grid-template-columns:repeat(2,minmax(0,1fr)); }
  .lp-stats div:nth-child(3) { border-left:none; }
  .lp-stats div:nth-child(n+3) { border-top:1px solid rgba(148,163,184,.16); }
  .lp-foot { grid-template-columns:1fr 1fr; }
  .lp-links { display:none; }
}
@media (max-width: 640px) {
  .st-key-lp_hero { min-height:auto; }
  .lp-grid.c4, .lp-grid.c3, .lp-principle, .lp-foot { grid-template-columns:1fr; }
  .lp-principle div + div { border-left:none; border-top:1px solid var(--border); }
  .lp-section { margin-top:3rem; }
  .st-key-lp_cta { padding:1.6rem 1.3rem !important; }
}
</style>
"""

# The product, drawn as a dashboard preview: KPI tiles, applications with their status, a document check.
_HERO_SVG = """<div class="lp-art"><svg viewBox="0 0 560 460" xmlns="http://www.w3.org/2000/svg" role="img"
 aria-label="Preview of the citizen dashboard: applications, their status and a document check">
<defs>
 <linearGradient id="g-card" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#10243F"/><stop offset="1" stop-color="#0B1A30"/></linearGradient>
 <linearGradient id="g-teal" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#2DD4BF"/><stop offset="1" stop-color="#0EA5E9"/></linearGradient>
 <linearGradient id="g-bar" x1="0" y1="1" x2="0" y2="0"><stop offset="0" stop-color="#0E7490"/><stop offset="1" stop-color="#2DD4BF"/></linearGradient>
</defs>
<g font-family="Inter,Segoe UI,sans-serif">
<rect x="20" y="16" width="500" height="390" rx="22" fill="url(#g-card)" stroke="#23405F"/>
<circle cx="48" cy="42" r="5" fill="#F87171"/><circle cx="66" cy="42" r="5" fill="#FBBF24"/><circle cx="84" cy="42" r="5" fill="#4ADE80"/>
<text x="110" y="47" font-size="13" fill="#8FA6BF">Citizen dashboard</text>
<rect x="380" y="30" width="122" height="24" rx="12" fill="url(#g-teal)"/>
<text x="394" y="47" font-size="11.5" font-weight="700" fill="#032B26">+ New application</text>
<line x1="20" y1="66" x2="520" y2="66" stroke="#1E3654"/>

<rect x="40" y="84" width="142" height="74" rx="14" fill="#13294A" stroke="#21406A"/>
<text x="56" y="108" font-size="11" fill="#8FA6BF">Applications</text><text x="56" y="140" font-size="26" font-weight="800" fill="#FFFFFF">3</text>
<rect x="198" y="84" width="142" height="74" rx="14" fill="#13294A" stroke="#21406A"/>
<text x="214" y="108" font-size="11" fill="#8FA6BF">Documents checked</text><text x="214" y="140" font-size="26" font-weight="800" fill="#FFFFFF">5</text>
<rect x="356" y="84" width="144" height="74" rx="14" fill="#13294A" stroke="#21406A"/>
<text x="372" y="108" font-size="11" fill="#8FA6BF">Action needed</text><text x="372" y="140" font-size="26" font-weight="800" fill="#FCA5A5">1</text>

<text x="40" y="190" font-size="12" font-weight="700" fill="#DCE6F2">My applications</text>
<g>
 <rect x="40" y="202" width="460" height="48" rx="12" fill="#0F2240" stroke="#1E3A5F"/>
 <rect x="54" y="214" width="24" height="24" rx="7" fill="#123F4A"/><text x="60" y="231" font-size="13" fill="#5EEAD4">&#9679;</text>
 <text x="90" y="224" font-size="12.5" font-weight="700" fill="#F1F5F9">Farmer Support Scheme</text>
 <text x="90" y="240" font-size="10.5" fill="#8FA6BF">Submitted · document verification</text>
 <rect x="396" y="215" width="92" height="22" rx="11" fill="#3B2F12"/><text x="410" y="230" font-size="10.5" font-weight="700" fill="#FBBF24">Under review</text>
</g>
<g>
 <rect x="40" y="258" width="460" height="48" rx="12" fill="#0F2240" stroke="#1E3A5F"/>
 <rect x="54" y="270" width="24" height="24" rx="7" fill="#1B2B45"/><text x="60" y="287" font-size="13" fill="#93A4BC">&#9679;</text>
 <text x="90" y="280" font-size="12.5" font-weight="700" fill="#F1F5F9">Small Business Support</text>
 <rect x="90" y="289" width="150" height="6" rx="3" fill="#1E3654"/><rect x="90" y="289" width="102" height="6" rx="3" fill="url(#g-teal)"/>
 <rect x="396" y="271" width="92" height="22" rx="11" fill="#0F3B40"/><text x="414" y="286" font-size="10.5" font-weight="700" fill="#5EEAD4">Draft · 68%</text>
</g>
<g>
 <rect x="40" y="314" width="460" height="48" rx="12" fill="#0F2240" stroke="#1E3A5F"/>
 <rect x="54" y="326" width="24" height="24" rx="7" fill="#40171C"/><text x="60" y="343" font-size="13" fill="#F87171">&#9679;</text>
 <text x="90" y="336" font-size="12.5" font-weight="700" fill="#F1F5F9">Livelihood Recovery</text>
 <text x="90" y="352" font-size="10.5" fill="#8FA6BF">Land area differs from the record</text>
 <rect x="396" y="327" width="92" height="22" rx="11" fill="#40171C"/><text x="413" y="342" font-size="10.5" font-weight="700" fill="#FCA5A5">Fix needed</text>
</g>
</g>
<g font-family="Inter,Segoe UI,sans-serif">
 <rect x="318" y="372" width="230" height="76" rx="16" fill="#0E2A3A" stroke="#2DD4BF" stroke-opacity=".45"/>
 <circle cx="346" cy="410" r="15" fill="#0F5F59"/>
 <path d="M339 410l5 5 10-11" stroke="#5EEAD4" stroke-width="3" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
 <text x="370" y="402" font-size="12.5" font-weight="700" fill="#FFFFFF">Identity card checked</text>
 <text x="370" y="420" font-size="10.5" fill="#99C7C0">Name matches the application</text>
 <text x="370" y="436" font-size="10" fill="#6F8CA6">Rule check · no AI involved</text>
</g>
</svg></div>"""
# Markdown would end the HTML block at a blank line, so the drawing is sent as one line.
HERO_ART = " ".join(line.strip() for line in _HERO_SVG.splitlines() if line.strip())

FEATURES = [
    ("travel_explore", "Scheme discovery",
     "Browse the configured schemes, who each is for, and exactly which documents they need.",
     ["Purpose and intended group", "Required documents up front", "Ask questions in plain language"]),
    ("fact_check", "Eligibility checking",
     "A preliminary screening compares your profile and answers with each scheme's published rules.",
     ["Criterion-by-criterion result", "Unknowns shown, never guessed", "Plain-language explanation"]),
    ("document_scanner", "Document verification",
     "Each upload is read and compared with your application the moment it arrives.",
     ["Type, name, date and area checks", "Clear fix instructions", "Unclear cases go to a person"]),
    ("timeline", "Application tracking",
     "Follow every stage, see who must act next, and answer correction requests in one place.",
     ["Stage-by-stage timeline", "Messages from case workers", "Withdraw at any time"]),
]

STEPS = [
    ("person_add", "Create your profile", "Enter your details once. Every check and application reuses them."),
    ("fact_check", "Check and apply", "Screen your eligibility, then complete one guided form that saves as you go."),
    ("document_scanner", "Upload and verify", "Documents are checked instantly against your application."),
    ("verified", "Decision by a person", "Case workers investigate and supervisors decide, each with a recorded reason."),
]

OUTCOMES = [
    ("ok", "check_circle", "Checks passed", "The document matches your application, so you can carry on."),
    ("fix", "error", "Correction needed",
     "A clear mismatch, such as a different land area or the wrong document type. You see what to fix before you submit."),
    ("rev", "person_search", "Sent for manual review",
     "When the software is not sure, for example a name written with initials, a case worker checks it by hand."),
]


def enter_role(role: str) -> None:
    """Button action: open the sign-in page for this role."""
    st.session_state["portal"] = role
    st.session_state["entered"] = True


def get_started() -> None:
    """Button action: a new citizen goes straight to the Sign up tab."""
    enter_role("CITIZEN")
    st.session_state["auth_tab"] = "Sign up"


@st.dialog("Sign in", width="small")
def _sign_in_dialog() -> None:
    st.caption("Choose how you use the service. Staff accounts are created by the department.")
    for role, title, symbol, _ in ROLE_CARDS:
        if st.button(title, key=f"pick_{role}", icon=f":material/{symbol}:", width="stretch",
                     type="primary" if role == "CITIZEN" else "secondary"):
            enter_role(role)
            st.rerun()


def _nav() -> bool:
    """Top bar inside the hero. Returns True when Sign in was pressed."""
    with st.container(key="lp_nav"):
        brand, links, theme, sign, start = st.columns([2.6, 3.4, 1.15, .95, 1.25], vertical_alignment="center")
        brand.markdown('<div class="brand"><span class="brand-mark">WR</span><div>'
                       '<div class="brand-name">Welfare Recovery</div>'
                       '<div class="brand-sub">Eligibility &amp; Recovery Agent</div></div></div>',
                       unsafe_allow_html=True)
        links.markdown('<nav class="lp-links" aria-label="Page sections"><a href="#features">Features</a>'
                       '<a href="#how-it-works">How it works</a><a href="#documents">Verification</a>'
                       '<a href="#get-started">Roles</a></nav>', unsafe_allow_html=True)
        with theme:
            theme_toggle("landing", stretch=True)
        pressed = sign.button("Sign in", key="lp_nav_sign_in", type="tertiary", width="stretch")
        start.button("Get started", key="lp_nav_start", type="primary", width="stretch", on_click=get_started)
    return pressed


def _hero() -> None:
    with st.container(key="lp_hero"):
        sign_in = _nav()
        text, art = st.columns([1.08, 1], gap="large", vertical_alignment="center")
        with text:
            st.markdown(
                '<span class="lp-eyebrow"><span class="dot"></span>Welfare &amp; Community Support</span>'
                '<div class="lp-h1">Welfare Support.<br><em>Simplified.</em></div>'
                '<div class="lp-lead">The <b>Welfare &amp; Community Support Eligibility Recovery Agent</b> helps '
                'citizens find the right scheme, check eligibility, verify documents and track every application, '
                'and helps staff recover applications that have stalled.</div>',
                unsafe_allow_html=True)
            with st.container(key="lp_cta_row"):
                one, two, _ = st.columns([1.15, 1, .6])
                one.button("Get started", key="lp_get_started", type="primary", icon=":material/arrow_forward:",
                           width="stretch", on_click=get_started)
                sign_in = two.button("Sign in", key="lp_sign_in", icon=":material/login:", width="stretch") or sign_in
            st.markdown(
                '<div class="lp-assure"><span><span class="i">rule</span>Rules check every case</span>'
                '<span><span class="i">auto_awesome</span>AI explains, never decides</span>'
                '<span><span class="i">how_to_reg</span>People approve</span></div>',
                unsafe_allow_html=True)
        art.markdown(HERO_ART, unsafe_allow_html=True)
        st.markdown('<div class="lp-stats">'
                    '<div><b>3 roles</b><span>Citizens, case workers and supervisors</span></div>'
                    '<div><b>Instant</b><span>Documents checked on upload</span></div>'
                    '<div><b>3 outcomes</b><span>Passed, needs correction, or a person reviews</span></div>'
                    '<div><b>Audited</b><span>Every decision recorded with a reason</span></div>'
                    '</div>', unsafe_allow_html=True)
    if sign_in:
        _sign_in_dialog()


def _section(kicker: str, title: str, sub: str, anchor: str, left: bool = False) -> None:
    st.markdown(f'<div class="lp-section{" left" if left else ""}" id="{anchor}"><div class="lp-kicker">{kicker}</div>'
                f'<div class="lp-h2">{title}</div><div class="lp-sub">{sub}</div></div>',
                unsafe_allow_html=True)


def _footer() -> None:
    st.markdown(
        '<footer><div class="lp-foot">'
        '<div><div class="brand"><span class="brand-mark">WR</span><div><div class="brand-name">Welfare Recovery</div>'
        '<div class="brand-sub">Eligibility &amp; Recovery Agent</div></div></div>'
        '<p>One place to discover schemes, check eligibility, verify documents and follow every application '
        'to a decision made by a person.</p></div>'
        '<div><h5>Platform</h5><ul><li>Scheme discovery</li><li>Eligibility screening</li>'
        '<li>Document verification</li><li>Application tracking</li></ul></div>'
        '<div><h5>For</h5><ul><li>Citizens</li><li>Case workers</li><li>Supervisors</li></ul></div>'
        '<div><h5>Trust</h5><ul><li>Rule-based checks</li><li>AI clearly labelled</li><li>Full audit trail</li>'
        '<li>Role-based access</li></ul></div>'
        '</div><div class="lp-legal"><span>Welfare &amp; Community Support Eligibility Recovery Agent</span>'
        '<span>Schemes, people and documents shown here are fictional sample data, not a government service.</span>'
        '</div></footer>', unsafe_allow_html=True)


def render_landing() -> None:
    st.markdown(LANDING_CSS, unsafe_allow_html=True)
    _hero()
    with st.container(key="lp_body"):
        _section("Features", "Everything an application needs, in one place",
                 "From the first question to the final decision, each step is clear for citizens and "
                 "accountable for staff.", "features")
        st.markdown('<div class="lp-grid c4">' + "".join(
            f'<div class="lp-card"><span class="lp-ico">{icon}</span><h4>{title}</h4><p>{text}</p>'
            f'<ul>{"".join(f"<li>{b}</li>" for b in bullets)}</ul></div>'
            for icon, title, text, bullets in FEATURES) + '</div>', unsafe_allow_html=True)

        _section("How it works", "From application to decision, without the guesswork",
                 "Fixed rules check every step, so the same application always gets the same result.",
                 "how-it-works")
        st.markdown('<div class="lp-grid c4">' + "".join(
            f'<div class="lp-card lp-step"><span class="n">0{i}</span><span class="lp-ico">{icon}</span>'
            f'<h4>{title}</h4><p>{text}</p></div>'
            for i, (icon, title, text) in enumerate(STEPS, start=1)) + '</div>', unsafe_allow_html=True)

        _section("Document verification", "Every document gets one of three clear results",
                 "Text is read from PDFs and photos, the document type is identified, and key details are "
                 "compared with the application. Definite problems block; uncertain ones go to a person.",
                 "documents")
        st.markdown('<div class="lp-grid c3">' + "".join(
            f'<div class="lp-card lp-out {tone}"><span class="lp-ico">{icon}</span><h4>{title}</h4><p>{text}</p></div>'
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

        _section("Get started", "Choose how you use the service",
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
                           '<p>Sign in to see what is holding it up and exactly what to do next.</p>',
                           unsafe_allow_html=True)
            action.button("Check my application", key="cta_bottom", type="primary", width="stretch",
                          icon=":material/arrow_forward:", on_click=enter_role, args=("CITIZEN",))
        _footer()
