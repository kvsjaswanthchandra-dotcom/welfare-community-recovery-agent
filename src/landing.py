"""The public landing page: a product website for the service, then one entry per role.

Sections: hero, platform overview, key features, how it works, application recovery, roles,
why it matters, a closing call to action and the footer.

Entering sets the role in session state; app.py then shows that role's sign-in and workspace.
Citizens sign up or sign in. Staff sign in with accounts created for them.

Every figure and every scheme, stage, criterion and document named on this page is read from the
published scheme configuration (src/schemes.py), not written here, so the page never claims more
than the service does. The page needs no database. All HTML is built here and every value taken
from the configuration is escaped. The hero stays deep navy in both themes; the rest of the page
follows the light or dark theme.
"""

import streamlit as st

from src.ui import theme_toggle
from src.ui_components import e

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
ROLE_POINTS = {
    "CITIZEN": ["Scheme discovery and eligibility screening", "One guided application form",
                "Instant document checks", "Stage-by-stage tracking"],
    "CASE_WORKER": ["Priority queue of assigned cases", "Document reviews and corrections",
                    "Suggested recovery steps", "AI drafts a person reviews"],
    "SUPERVISOR": ["Decisions with recorded reasons", "Case assignment and workload",
                   "Delay and escalation monitoring", "Append-only audit log"],
}

NAV_LINKS = [("overview", "Overview"), ("features", "Features"), ("how-it-works", "How it works"),
             ("recovery", "Recovery"), ("roles", "Roles")]

LANDING_CSS = """
<style>
/* Full-bleed page: sections set their own side padding. */
[data-testid="stMain"] .block-container { max-width:100% !important; padding:0 !important; }
[data-testid="stHeader"] { display:none; }
[data-testid="stMain"] { scroll-behavior:smooth; }
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] { gap:0 !important; }
.st-key-lp_hero, .st-key-lp_body { padding-left:max(1.4rem, calc((100vw - 1240px) / 2)) !important;
  padding-right:max(1.4rem, calc((100vw - 1240px) / 2)) !important; }
.lp-anchor { scroll-margin-top:1.2rem; }

/* ---------- Hero (navy in both themes) ---------- */
.st-key-lp_hero { position:relative; min-height:min(100dvh, 880px); padding-top:.9rem; padding-bottom:3rem; overflow:hidden;
  background:
    radial-gradient(820px 520px at 88% 12%, rgba(45,212,191,.20), transparent 62%),
    radial-gradient(640px 480px at 0% 100%, rgba(59,130,246,.16), transparent 60%),
    radial-gradient(480px 300px at 55% 0%, rgba(148,163,233,.10), transparent 70%),
    linear-gradient(165deg, #050E22 0%, #071B33 46%, #09293A 80%, #0A3340 100%); }
.st-key-lp_hero::before { content:""; position:absolute; inset:0; pointer-events:none; opacity:.55;
  background-image:radial-gradient(rgba(148,163,184,.16) 1px, transparent 1px); background-size:26px 26px;
  mask-image:radial-gradient(ellipse 70% 60% at 70% 30%, #000 20%, transparent 75%);
  -webkit-mask-image:radial-gradient(ellipse 70% 60% at 70% 30%, #000 20%, transparent 75%); }
.st-key-lp_hero > div { position:relative; }
.st-key-lp_hero, .st-key-lp_hero p, .st-key-lp_hero span, .st-key-lp_hero div { color:#E2ECF6; }

.st-key-lp_nav { position:relative; z-index:2; padding:.5rem .7rem .5rem 1rem; margin:0 0 2.2rem; border-radius:18px;
  background:rgba(255,255,255,.04); border:1px solid rgba(148,163,184,.16);
  backdrop-filter:blur(12px); -webkit-backdrop-filter:blur(12px); }
.st-key-lp_nav .brand { margin:0; }
.st-key-lp_nav .brand-name { color:#FFFFFF !important; }
.st-key-lp_nav .brand-sub { color:#8FB3C7 !important; opacity:1; }
.lp-links { display:flex; gap:.35rem; justify-content:center; font-size:.88rem; }
.lp-links a { color:#B9CBDD !important; text-decoration:none; font-weight:500; padding:.42rem .75rem; border-radius:999px;
  transition:color .15s, background .15s; white-space:nowrap; }
.lp-links a:hover { color:#FFFFFF !important; background:rgba(255,255,255,.07); }
.st-key-lp_hero .stButton button { min-height:2.6rem; border-radius:12px; white-space:nowrap; }
.st-key-lp_hero button[data-testid="stBaseButton-primary"] { background:#2DD4BF !important; border-color:#2DD4BF !important;
  box-shadow:0 10px 28px rgba(45,212,191,.28) !important; }
.st-key-lp_hero button[data-testid="stBaseButton-primary"] * { color:#032B26 !important; }
.st-key-lp_hero button[data-testid="stBaseButton-primary"]:hover { background:#5EEAD4 !important; border-color:#5EEAD4 !important; }
.st-key-lp_hero button[data-testid="stBaseButton-secondary"] { background:rgba(255,255,255,.05) !important;
  border:1px solid rgba(203,213,225,.3) !important; }
.st-key-lp_hero button[data-testid="stBaseButton-secondary"] * { color:#F1F5F9 !important; }
.st-key-lp_hero button[data-testid="stBaseButton-secondary"]:hover { background:rgba(255,255,255,.12) !important; }
.st-key-lp_hero button[data-testid="stBaseButton-tertiary"] * { color:#DCE6F2 !important; }
.st-key-lp_hero button[data-testid="stBaseButton-tertiary"]:hover { background:rgba(255,255,255,.08) !important; }
.st-key-lp_cta_row { margin-top:.4rem; }
.st-key-lp_cta_row .stButton button { min-height:3.15rem; font-size:1rem; padding:0 1.5rem; }
.lp-ghost { display:flex; align-items:center; justify-content:center; gap:.5rem; height:3.15rem; border-radius:12px;
  border:1px solid rgba(203,213,225,.3); background:rgba(255,255,255,.05); color:#F1F5F9 !important; font-weight:600;
  text-decoration:none !important; transition:background .18s, border-color .18s, transform .18s; }
.lp-ghost:hover { background:rgba(255,255,255,.12); border-color:rgba(226,232,240,.55); transform:translateY(-1px); }
.lp-ghost .i { font-family:'Material Symbols Rounded'; font-size:1.2rem; }

.lp-eyebrow { display:inline-flex; align-items:center; gap:.5rem; background:rgba(45,212,191,.09);
  border:1px solid rgba(45,212,191,.28); border-radius:999px; padding:.34rem .9rem; font-size:.78rem;
  font-weight:600; color:#99F6E4 !important; }
.lp-eyebrow .i { font-family:'Material Symbols Rounded'; font-size:1rem; color:#5EEAD4 !important; }
.stApp h1.lp-h1, .stApp h2.lp-h2, .stApp .lp-sec.center h2.lp-h2 { margin-left:auto !important; margin-right:auto !important; }
.stApp h2.lp-quote { padding:0 !important; }
.stApp h1.lp-h1 { font-size:clamp(2.1rem, 3.5vw, 3.05rem) !important; line-height:1.1 !important; margin-bottom:1.1rem !important; }
.stApp h2.lp-h2 { font-size:clamp(1.65rem, 2.6vw, 2.3rem) !important; line-height:1.15 !important; margin:0 0 .75rem !important; }
.stApp .lp-sec.center h2.lp-h2 { margin-left:auto !important; margin-right:auto !important; }
.stApp h2.lp-quote { font-size:clamp(1.5rem, 2.4vw, 2rem) !important; line-height:1.25 !important; margin:0 0 .4rem !important; }
.lp-h1 { font-family:var(--font-heading); font-size:clamp(2.3rem, 4.3vw, 3.65rem); line-height:1.07; font-weight:800;
  letter-spacing:-.035em; margin:1.15rem 0 1.1rem; color:#FFFFFF !important; max-width:40rem; padding-bottom:.1rem; }
.lp-h1 span { color:#5EEAD4 !important; }
.lp-lead { font-size:1.13rem; line-height:1.65; color:#B9CBDD !important; max-width:33rem; margin-bottom:1.5rem; }

/* Hero preview: built from the published scheme configuration */
.lp-stage { position:relative; padding:1.2rem 0 2.6rem 1.6rem; animation:lp-in .8s cubic-bezier(.16,1,.3,1) both; }
@keyframes lp-in { from { opacity:0; transform:translateY(14px); } to { opacity:1; transform:none; } }
.pv { position:relative; border-radius:22px; padding:1.15rem 1.2rem 1.4rem; background:linear-gradient(180deg, rgba(20,38,64,.88), rgba(10,24,44,.92));
  border:1px solid rgba(148,163,184,.2); box-shadow:0 30px 70px rgba(0,0,0,.45), inset 0 1px 0 rgba(255,255,255,.07); }
.pv-top { display:flex; align-items:center; justify-content:space-between; gap:.6rem; margin-bottom:.9rem; }
.pv-title { font-family:var(--font-heading); font-weight:700; font-size:.98rem; color:#FFFFFF !important; }
.pv-sub { font-size:.74rem; color:#8FA6BF !important; }
.pv-tag { font-size:.7rem; font-weight:700; color:#5EEAD4 !important; background:rgba(45,212,191,.12);
  border:1px solid rgba(45,212,191,.3); border-radius:999px; padding:.18rem .6rem; white-space:nowrap; }
.pv-row { display:flex; align-items:center; gap:.8rem; padding:.7rem .75rem; border-radius:14px; background:rgba(255,255,255,.035);
  border:1px solid rgba(148,163,184,.12); margin-top:.5rem; }
.pv-ico { font-family:'Material Symbols Rounded'; font-size:1.3rem; width:2.4rem; height:2.4rem; border-radius:12px; flex:none;
  display:inline-flex; align-items:center; justify-content:center; background:rgba(45,212,191,.13); color:#5EEAD4 !important; }
.pv-name { font-weight:650; font-size:.9rem; color:#F1F5F9 !important; }
.pv-meta { font-size:.74rem; color:#8FA6BF !important; }
.pv-row .pv-count { margin-left:auto; text-align:right; font-size:.72rem; color:#8FA6BF !important; white-space:nowrap; }
.pv-row .pv-count b { display:block; font-size:.95rem; color:#FFFFFF !important; }
.pv-flow { margin-top:1rem; padding-top:.9rem; border-top:1px solid rgba(148,163,184,.14); }
.pv-flow-t { font-size:.74rem; color:#8FA6BF !important; margin-bottom:.15rem; }
.pv .journey .jr-step::before { background:rgba(148,163,184,.22); }
.pv .journey .jr-step.done::before, .pv .journey .jr-step.now::before { background:#2DD4BF; }
.pv .jr-dot { background:#0B1B33; border-color:rgba(148,163,184,.35); }
.pv .jr-step.done .jr-dot { background:#2DD4BF; border-color:#2DD4BF; }
.pv .jr-step.now .jr-dot { border-color:#2DD4BF; box-shadow:0 0 0 5px rgba(45,212,191,.18); }
.pv .jr-name { color:#9FB5CA !important; } .pv .jr-step.now .jr-name { color:#5EEAD4 !important; }
.pv-float { position:absolute; border-radius:16px; padding:.75rem .9rem; background:rgba(12,30,52,.92);
  border:1px solid rgba(94,234,212,.3); box-shadow:0 18px 40px rgba(0,0,0,.4); backdrop-filter:blur(10px);
  -webkit-backdrop-filter:blur(10px); animation:lp-float 7s ease-in-out infinite; }
.pv-float.a { left:-1.1rem; bottom:-2.5rem; width:15.5rem; }
.pv-float.b { right:-1.2rem; bottom:-1.3rem; animation-delay:-3.5s; }
.lp-stage { padding-bottom:4rem !important; }
.pv-float .ft { font-size:.8rem; font-weight:700; color:#FFFFFF !important; margin-bottom:.4rem; display:flex; gap:.4rem; align-items:center; }
.pv-float .ft .i { font-family:'Material Symbols Rounded'; color:#5EEAD4 !important; font-size:1.05rem; }
.pv-chips { display:flex; flex-wrap:wrap; gap:.3rem; }
.pv-chip { font-size:.68rem; font-weight:600; border-radius:999px; padding:.14rem .5rem; }
.pv-chip.ok { background:rgba(74,222,128,.14); color:#86EFAC !important; }
.pv-chip.fix { background:rgba(248,113,113,.15); color:#FCA5A5 !important; }
.pv-chip.rev { background:rgba(251,191,36,.14); color:#FCD34D !important; }
.pv-who { display:flex; gap:.45rem; font-size:.72rem; font-weight:600; }
.pv-who span { padding:.16rem .5rem; border-radius:999px; background:rgba(255,255,255,.06); color:#DCE6F2 !important; }
.pv-who .r { color:#5EEAD4 !important; } .pv-who .a { color:#C4B5FD !important; } .pv-who .p { color:#FCD34D !important; }
@keyframes lp-float { 50% { transform:translateY(-7px); } }

/* ---------- Body (follows the theme) ---------- */
.st-key-lp_body { padding-top:.5rem; padding-bottom:1rem; }
.lp-sec { margin:5.2rem 0 1.8rem; }
.lp-sec.center { text-align:center; }
.lp-kicker { display:inline-flex; align-items:center; gap:.4rem; color:var(--primary); font-size:.78rem; font-weight:700;
  letter-spacing:.08em; text-transform:uppercase; margin-bottom:.55rem; }
.lp-h2 { font-family:var(--font-heading); font-size:clamp(1.7rem, 2.9vw, 2.45rem); font-weight:800; color:var(--heading);
  letter-spacing:-.03em; margin:0 0 .6rem; line-height:1.12; max-width:46rem; }
.lp-sec.center .lp-h2 { margin-left:auto; margin-right:auto; }
.lp-sub { color:var(--muted); font-size:1.04rem; line-height:1.65; max-width:42rem; }
.lp-sec.center .lp-sub { margin:0 auto; }

/* Overview: statement and figures from the configuration */
.lp-overview { display:grid; grid-template-columns:1.15fr 1fr; gap:2.4rem; align-items:center; margin-top:4.6rem; }
.lp-figs { display:grid; grid-template-columns:repeat(2, minmax(0,1fr)); gap:.9rem; }
.lp-fig { background:var(--surface); border:1px solid var(--border); border-radius:18px; padding:1.1rem 1.2rem;
  box-shadow:var(--shadow); }
.lp-fig b { display:block; font-family:var(--font-heading); font-size:2.1rem; line-height:1; color:var(--heading); letter-spacing:-.03em; }
.lp-fig span { display:block; color:var(--muted); font-size:.86rem; margin-top:.4rem; line-height:1.4; }
.lp-fig.t { background:linear-gradient(140deg, color-mix(in srgb, var(--primary) 14%, var(--surface)), var(--surface)); }

/* Features: bento grid with mixed cell sizes */
.lp-bento { display:grid; grid-template-columns:repeat(3, minmax(0,1fr)); gap:1rem; }
.lp-cell { position:relative; overflow:hidden; background:var(--surface); border:1px solid var(--border); border-radius:22px;
  padding:1.5rem 1.5rem 1.35rem; box-shadow:var(--shadow); transition:transform .25s cubic-bezier(.16,1,.3,1), box-shadow .25s; }
.lp-cell:hover { transform:translateY(-3px); box-shadow:var(--shadow-hover); }
.lp-cell.w2 { grid-column:span 2; }
.lp-cell.teal { background:radial-gradient(420px 220px at 100% 0%, color-mix(in srgb, var(--primary) 18%, transparent), transparent 70%), var(--surface); }
.lp-cell.blue { background:radial-gradient(420px 240px at 0% 100%, color-mix(in srgb, var(--info) 14%, transparent), transparent 70%), var(--surface); }
.lp-cell.navy { background:linear-gradient(150deg, #0A1F3A, #0C3442); border-color:rgba(94,234,212,.2); }
.lp-cell.navy h4, .lp-cell.navy p { color:#E6EEF7 !important; } .lp-cell.navy p { color:#AFC3D6 !important; }
.lp-ico { display:inline-flex; align-items:center; justify-content:center; width:2.8rem; height:2.8rem; border-radius:14px;
  background:var(--primary-soft); color:var(--primary-ink) !important; font-family:'Material Symbols Rounded'; font-size:1.5rem; margin-bottom:.95rem; }
.lp-cell.navy .lp-ico { background:rgba(45,212,191,.14); color:#5EEAD4 !important; }
.lp-cell h4 { margin:0 0 .4rem; font-family:var(--font-heading); font-size:1.15rem; font-weight:700; color:var(--heading); letter-spacing:-.01em; }
.lp-cell p { margin:0; color:var(--muted); font-size:.93rem; line-height:1.6; max-width:34rem; }
.lp-schemes { display:flex; flex-wrap:wrap; gap:.55rem; margin-top:1.15rem; }
.lp-scheme { display:inline-flex; align-items:center; gap:.5rem; padding:.45rem .8rem .45rem .5rem; border-radius:999px;
  background:var(--surface); border:1px solid var(--border); font-size:.84rem; font-weight:600; color:var(--text); box-shadow:var(--shadow); }
.lp-scheme .i { font-family:'Material Symbols Rounded'; font-size:1.05rem; width:1.75rem; height:1.75rem; border-radius:50%;
  display:inline-flex; align-items:center; justify-content:center; background:var(--primary-soft); color:var(--primary-ink); }
.lp-crit { margin-top:1rem; display:flex; flex-direction:column; gap:.45rem; }
.lp-crit div { display:flex; align-items:center; gap:.55rem; font-size:.83rem; color:var(--text-2); padding:.45rem .65rem;
  border-radius:10px; background:var(--surface-2); }
.lp-crit .i { font-family:'Material Symbols Rounded'; color:var(--primary); font-size:1.05rem; }
.lp-outs { display:flex; flex-direction:column; gap:.5rem; margin-top:1.05rem; }
.lp-out { display:flex; gap:.6rem; align-items:flex-start; font-size:.84rem; color:#DCE6F2 !important; }
.lp-out .i { font-family:'Material Symbols Rounded'; font-size:1.15rem; }
.lp-out.ok .i { color:#4ADE80 !important; } .lp-out.fix .i { color:#F87171 !important; } .lp-out.rev .i { color:#FBBF24 !important; }
.lp-out b { color:#FFFFFF !important; }
.lp-track { margin-top:1.2rem; padding:1rem 1rem .6rem; border-radius:16px; background:var(--surface-2); border:1px solid var(--border); }
.lp-track .jr-name small { display:block; color:var(--muted); font-size:.64rem; font-weight:500; }

/* How it works: a connected sequence */
.lp-steps { display:grid; grid-template-columns:repeat(4, minmax(0,1fr)); gap:1.2rem; position:relative; margin-top:.6rem; }
.lp-steps::before { content:""; position:absolute; top:1.75rem; left:12%; right:12%; height:2px;
  background:linear-gradient(90deg, var(--primary), var(--accent)); opacity:.35; }
.lp-step { position:relative; text-align:center; padding:0 .6rem; }
.lp-step .dot { position:relative; z-index:1; width:3.5rem; height:3.5rem; margin:0 auto 1rem; border-radius:50%;
  display:flex; align-items:center; justify-content:center; background:var(--surface); border:2px solid var(--primary);
  box-shadow:0 0 0 6px var(--bg), var(--shadow); font-family:'Material Symbols Rounded'; font-size:1.5rem; color:var(--primary-ink); }
.lp-step h4 { margin:0 0 .35rem; font-family:var(--font-heading); font-size:1.05rem; color:var(--heading); }
.lp-step p { margin:0 auto; color:var(--muted); font-size:.9rem; line-height:1.55; max-width:15rem; }
.lp-step .who { display:inline-block; margin-top:.6rem; font-size:.72rem; font-weight:600; padding:.15rem .6rem; border-radius:999px;
  background:var(--surface-2); color:var(--text-2); border:1px solid var(--border); }

/* Recovery: text and a vertical chain */
.lp-recover { display:grid; grid-template-columns:1fr 1.05fr; gap:3rem; align-items:center; }
.lp-signals { margin:1.3rem 0 0; padding:0; list-style:none; display:flex; flex-direction:column; gap:.75rem; }
.lp-signals li { display:flex; gap:.75rem; align-items:flex-start; }
.lp-signals .i { font-family:'Material Symbols Rounded'; font-size:1.2rem; width:2.2rem; height:2.2rem; flex:none; border-radius:11px;
  display:inline-flex; align-items:center; justify-content:center; background:var(--warning-soft); color:var(--warning); }
.lp-signals b { display:block; color:var(--heading); font-size:.95rem; }
.lp-signals span { color:var(--muted); font-size:.87rem; line-height:1.5; }
.lp-chain { position:relative; padding:1.4rem 1.4rem 1.2rem; border-radius:24px; background:var(--surface);
  border:1px solid var(--border); box-shadow:var(--shadow-hover); }
.lp-link { display:grid; grid-template-columns:2.6rem 1fr auto; gap:.9rem; align-items:center; position:relative; padding:.75rem 0; }
.lp-link:not(:last-child)::after { content:""; position:absolute; left:1.28rem; top:3.25rem; bottom:-.75rem; width:2px;
  background:var(--border-strong); }
.lp-link .n { width:2.6rem; height:2.6rem; border-radius:50%; display:flex; align-items:center; justify-content:center;
  font-family:'Material Symbols Rounded'; font-size:1.3rem; background:var(--primary-soft); color:var(--primary-ink); z-index:1; }
.lp-link b { display:block; color:var(--heading); font-size:.97rem; }
.lp-link span { color:var(--muted); font-size:.85rem; line-height:1.45; }
.lp-tag { font-size:.7rem; font-weight:700; padding:.18rem .6rem; border-radius:999px; white-space:nowrap; }
.lp-tag.rule { background:var(--primary-soft); color:var(--primary-ink); }
.lp-tag.person { background:var(--warning-soft); color:var(--warning); }
.lp-tag.ai { background:var(--ai-soft); color:var(--ai); }

/* Roles */
[class*="st-key-role_card_"] { padding:0 !important; overflow:hidden; }
[class*="st-key-role_card_"] > div { gap:0 !important; }
.lp-role-top { padding:1.4rem 1.4rem 1.1rem; background:linear-gradient(150deg, color-mix(in srgb, var(--primary) 12%, var(--surface)), var(--surface));
  border-bottom:1px solid var(--border); }
.st-key-role_card_CASE_WORKER .lp-role-top { background:linear-gradient(150deg, color-mix(in srgb, var(--info) 12%, var(--surface)), var(--surface)); }
.st-key-role_card_SUPERVISOR .lp-role-top { background:linear-gradient(150deg, color-mix(in srgb, var(--warning) 12%, var(--surface)), var(--surface)); }
.lp-role-top .lp-ico { margin-bottom:.8rem; }
.lp-role-top h4 { margin:0 0 .3rem; font-family:var(--font-heading); font-size:1.2rem; color:var(--heading); }
.lp-role-top p { margin:0; color:var(--muted); font-size:.9rem; line-height:1.55; min-height:4.2rem; }
.lp-role-list { list-style:none; margin:0; padding:1rem 1.4rem .3rem; }
.lp-role-list li { display:flex; gap:.5rem; align-items:center; padding:.28rem 0; font-size:.88rem; color:var(--text-2); }
.lp-role-list li::before { content:"check_circle"; font-family:'Material Symbols Rounded'; color:var(--primary); font-size:1.05rem; }
[class*="st-key-role_card_"] [data-testid="stCaptionContainer"] { padding:0 1.4rem; }
[class*="st-key-role_card_"] .stButton { padding:.7rem 1.4rem 1.4rem; }
[class*="st-key-role_card_"] .stButton button { min-height:2.8rem; }

/* Why it matters */
.lp-why { display:grid; grid-template-columns:1fr 1.25fr; gap:2.6rem; align-items:start; }
.lp-quote { font-family:var(--font-heading); font-size:clamp(1.5rem, 2.4vw, 2rem); font-weight:700; line-height:1.25;
  letter-spacing:-.02em; color:var(--heading); }
.lp-quote span { color:var(--primary); }
.lp-princ { display:grid; grid-template-columns:repeat(3, minmax(0,1fr)); border-radius:20px; overflow:hidden;
  border:1px solid var(--border); background:var(--surface); box-shadow:var(--shadow); }
.lp-princ div { padding:1.3rem 1.25rem; }
.lp-princ div + div { border-left:1px solid var(--border); }
.lp-princ .i { font-family:'Material Symbols Rounded'; font-size:1.4rem; }
.lp-princ .rule .i { color:var(--primary); } .lp-princ .ai .i { color:var(--ai); } .lp-princ .human .i { color:var(--warning); }
.lp-princ b { display:block; font-family:var(--font-heading); font-size:1.05rem; color:var(--heading); margin:.45rem 0 .3rem; }
.lp-princ p { margin:0; color:var(--muted); font-size:.88rem; line-height:1.55; }
.lp-commit { display:flex; flex-wrap:wrap; gap:.55rem; margin-top:1rem; }
.lp-commit > span { display:inline-flex; align-items:center; gap:.4rem; font-size:.84rem; font-weight:600; color:var(--text-2);
  padding:.4rem .8rem; border-radius:999px; background:var(--surface); border:1px solid var(--border); }
.lp-commit .i { font-family:'Material Symbols Rounded'; color:var(--primary); font-size:1.05rem; }

/* Closing call to action and footer */
.st-key-lp_cta { margin-top:5rem; border-radius:26px; padding:2.4rem 2.6rem !important; overflow:hidden; position:relative;
  background:radial-gradient(600px 300px at 92% 0%, rgba(45,212,191,.28), transparent 60%),
             linear-gradient(120deg, #071A33 0%, #0A2E45 55%, #0D4D57 100%); box-shadow:0 24px 60px rgba(7,26,51,.28); }
.st-key-lp_cta p, .st-key-lp_cta div { color:#C7D8E8; }
.lp-cta-t { font-family:var(--font-heading); font-size:1.8rem !important; font-weight:800; margin:0 0 .4rem; line-height:1.2;
  color:#FFFFFF !important; letter-spacing:-.02em; }
.st-key-lp_cta button[data-testid="stBaseButton-primary"] { background:#2DD4BF !important; border-color:#2DD4BF !important; min-height:3rem; }
.st-key-lp_cta button[data-testid="stBaseButton-primary"] * { color:#032B26 !important; }
.lp-foot { display:grid; grid-template-columns:1.7fr 1fr 1fr 1fr; gap:2rem; margin-top:4rem; padding:2.4rem 0 1.6rem;
  border-top:1px solid var(--border); }
.lp-foot h5 { font-family:var(--font-heading); font-size:.82rem; color:var(--heading); margin:0 0 .8rem; }
.lp-foot p, .lp-foot li { color:var(--muted); font-size:.86rem; line-height:1.6; margin:0; }
.lp-foot ul { list-style:none; padding:0; margin:0; }
.lp-foot li { padding:.18rem 0; }
.lp-foot a { color:var(--muted) !important; text-decoration:none; } .lp-foot a:hover { color:var(--primary) !important; }
.lp-foot .brand { margin-bottom:.8rem; }
.lp-foot .brand-name { color:var(--heading); }
.lp-foot .brand-sub { color:var(--muted); opacity:1; }
.lp-legal { display:flex; justify-content:space-between; flex-wrap:wrap; gap:.6rem; border-top:1px solid var(--border);
  padding:1.1rem 0 1.6rem; color:var(--muted); font-size:.78rem; }

@media (prefers-reduced-motion: reduce) { .lp-stage, .pv-float, .lp-cell { animation:none !important; transition:none !important; } }
@media (max-width: 1100px) {
  .lp-links { display:none; }
  .lp-overview, .lp-recover, .lp-why { grid-template-columns:1fr; gap:1.8rem; }
  .lp-stage { padding-left:0; }
}
@media (max-width: 860px) {
  .lp-bento { grid-template-columns:1fr; } .lp-cell.w2 { grid-column:auto; }
  .lp-steps { grid-template-columns:repeat(2, minmax(0,1fr)); row-gap:2rem; } .lp-steps::before { display:none; }
  .lp-princ { grid-template-columns:1fr; } .lp-princ div + div { border-left:none; border-top:1px solid var(--border); }
  .lp-foot { grid-template-columns:1fr 1fr; }
  .pv-float.b { display:none; }
}
@media (max-width: 640px) {
  .st-key-lp_hero { min-height:auto; }
  .lp-steps, .lp-figs, .lp-foot { grid-template-columns:1fr; }
  .lp-sec { margin-top:3.4rem; }
  .pv-float { position:static; width:auto !important; margin-top:.8rem; animation:none; }
  .lp-stage { padding:0; }
  .st-key-lp_cta { padding:1.6rem 1.3rem !important; }
}
</style>
"""

BRAND = ('<div class="brand"><span class="brand-mark">WR</span><div><div class="brand-name">Welfare Recovery</div>'
         '<div class="brand-sub">Eligibility &amp; Recovery Agent</div></div></div>')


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


# --- Facts from the published scheme configuration -----------------------------------------


def _facts() -> dict:
    """Schemes, criteria, documents and stages as published. Empty lists if the configuration
    cannot be read, so the landing page still opens."""
    try:
        from src import citizen_service as svc
        from src.schemes import get_scheme_rules, load_scheme_config
        schemes = svc.list_schemes()
        config = load_scheme_config()
        stages, documents, criteria = {}, set(), {}
        for s in schemes:
            rules = get_scheme_rules(s["scheme_id"])["stages"]
            stages[s["scheme_id"]] = [(name, rules[name].get("max_days")) for name in rules if name != "REJECTED"]
            scheme = config.schemes[s["scheme_id"]]
            documents.update(scheme.required_documents)
            criteria[s["scheme_id"]] = [c.summary for c in scheme.eligibility_criteria]
        return {"schemes": schemes, "stages": stages, "documents": sorted(documents), "criteria": criteria}
    except Exception:  # the page must render even with a broken configuration
        return {"schemes": [], "stages": {}, "documents": [], "criteria": {}}


def _label(stage: str) -> str:
    return stage.replace("_", " ").title()


def _journey(stages: list[tuple[str, int | None]], current: int, limits: bool = False) -> str:
    cells = ""
    for i, (name, days) in enumerate(stages):
        state = "done" if i < current else ("now" if i == current else "")
        limit = f"<small>{days} day limit</small>" if limits and days else ""
        cells += (f'<div class="jr-step {state}"><span class="jr-dot" aria-hidden="true"></span>'
                  f'<span class="jr-name">{e(_label(name))}{limit}</span></div>')
    return f'<div class="journey">{cells}</div>'


# --- Hero ------------------------------------------------------------------------------------


def _nav() -> bool:
    """Top bar inside the hero. Returns True when Sign in was pressed."""
    with st.container(key="lp_nav"):
        brand, links, theme, sign, start = st.columns([2.5, 4.1, 1.25, .95, 1.25], vertical_alignment="center")
        brand.markdown(BRAND, unsafe_allow_html=True)
        links.markdown('<nav class="lp-links" aria-label="Page sections">' + "".join(
            f'<a href="#{anchor}">{label}</a>' for anchor, label in NAV_LINKS) + '</nav>', unsafe_allow_html=True)
        with theme:
            theme_toggle("landing", stretch=True)
        pressed = sign.button("Sign in", key="lp_nav_sign_in", type="tertiary", width="stretch")
        start.button("Get started", key="lp_nav_start", type="primary", width="stretch", on_click=get_started)
    return pressed


def _preview(facts: dict) -> str:
    """The hero visual: the published schemes and the stages every application follows."""
    rows = "".join(
        f'<div class="pv-row"><span class="pv-ico" aria-hidden="true">{e(s["icon"])}</span><div>'
        f'<div class="pv-name">{e(s["name"])}</div><div class="pv-meta">{e(s["short_purpose"])}</div></div>'
        f'<div class="pv-count"><b>{len(s["criteria"])} / {len(s["documents"])}</b>criteria / documents</div></div>'
        for s in facts["schemes"])
    first = next(iter(facts["stages"].values()), [])
    flow = (f'<div class="pv-flow"><div class="pv-flow-t">Every application follows the same recorded stages</div>'
            f'{_journey(first, 1)}</div>') if first else ""
    return (
        '<div class="lp-stage" role="img" aria-label="The published schemes, with their eligibility criteria, '
        'required documents and the stages an application moves through">'
        f'<div class="pv"><div class="pv-top"><div><div class="pv-title">Published schemes</div>'
        f'<div class="pv-sub">Read live from the scheme configuration</div></div>'
        f'<span class="pv-tag">{len(facts["schemes"])} schemes</span></div>{rows}{flow}</div>'
        '<div class="pv-float a"><div class="ft"><span class="i">document_scanner</span>Every upload is checked</div>'
        '<div class="pv-chips"><span class="pv-chip ok">Checks passed</span><span class="pv-chip fix">Needs correction</span>'
        '<span class="pv-chip rev">A person reviews</span></div></div>'
        '<div class="pv-float b"><div class="pv-who"><span class="r">Rules detect</span><span class="a">AI explains</span>'
        '<span class="p">People decide</span></div></div>'
        '</div>')


def _hero(facts: dict) -> None:
    with st.container(key="lp_hero"):
        sign_in = _nav()
        text, art = st.columns([1.02, 1], gap="large", vertical_alignment="center")
        with text:
            st.markdown(
                '<span class="lp-eyebrow"><span class="i">volunteer_activism</span>Welfare &amp; community support</span>'
                '<h1 class="lp-h1">Making welfare support more <span>accessible, transparent and reliable.</span></h1>'
                '<div class="lp-lead">Find schemes, check eligibility, verify documents and follow every '
                'application, while staff recover the ones that stall.</div>',
                unsafe_allow_html=True)
            with st.container(key="lp_cta_row"):
                one, two, _ = st.columns([1.1, 1.15, .55])
                one.button("Get started", key="lp_get_started", type="primary", icon=":material/arrow_forward:",
                           width="stretch", on_click=get_started)
                two.markdown('<a class="lp-ghost" href="#features"><span class="i">explore</span>Explore features</a>',
                             unsafe_allow_html=True)
        art.markdown(_preview(facts), unsafe_allow_html=True)
    if sign_in:
        _sign_in_dialog()


# --- Body sections ---------------------------------------------------------------------------


def _head(anchor: str, title: str, sub: str, *, kicker: str | None = None, center: bool = False) -> None:
    kick = f'<div class="lp-kicker">{e(kicker)}</div>' if kicker else ""
    st.markdown(f'<div class="lp-sec lp-anchor{" center" if center else ""}" id="{anchor}">{kick}'
                f'<h2 class="lp-h2">{e(title)}</h2><div class="lp-sub">{e(sub)}</div></div>', unsafe_allow_html=True)


def _overview(facts: dict) -> None:
    stage_count = max((len(v) for v in facts["stages"].values()), default=0)
    figs = [("t", len(facts["schemes"]), "published schemes, each with its own criteria and documents"),
            ("", len(facts["documents"]), "document types checked against the application"),
            ("", stage_count, "recorded stages from submission to completion"),
            ("t", 3, "roles: citizens, case workers and supervisors")]
    st.markdown(
        '<div class="lp-overview lp-anchor" id="overview"><div>'
        '<h2 class="lp-h2">One service, from the first question to the final decision.</h2>'
        '<div class="lp-sub">Citizens see what a scheme asks for before they apply and know where their application '
        'stands. Staff see which applications have stalled and why, and every decision is made by a person with a '
        'recorded reason.</div></div>'
        '<div class="lp-figs">' + "".join(f'<div class="lp-fig {tone}"><b>{n}</b><span>{e(text)}</span></div>'
                                          for tone, n, text in figs) + '</div></div>',
        unsafe_allow_html=True)


def _features(facts: dict) -> None:
    _head("features", "Everything an application needs, in one place",
          "Four capabilities that work together, each built on fixed rules you can read.",
          kicker="Key features", center=True)
    schemes = "".join(f'<span class="lp-scheme"><span class="i">{e(s["icon"])}</span>{e(s["name"])}</span>'
                      for s in facts["schemes"])
    first_id = next(iter(facts["criteria"]), None)
    crit = "".join(f'<div><span class="i">rule</span>{e(c)}</div>' for c in facts["criteria"].get(first_id, [])[:3])
    stages = next(iter(facts["stages"].values()), [])
    st.markdown(
        '<div class="lp-bento">'
        '<div class="lp-cell w2 teal"><span class="lp-ico">travel_explore</span><h4>Scheme discovery</h4>'
        '<p>See who each scheme is for, what it asks and which documents it needs, before starting an application. '
        f'Questions are answered in plain language from the scheme\'s own rules.</p><div class="lp-schemes">{schemes}</div></div>'
        '<div class="lp-cell"><span class="lp-ico">fact_check</span><h4>Eligibility verification</h4>'
        '<p>A preliminary screening compares a profile with each published criterion. Unknowns are shown, never guessed.</p>'
        f'<div class="lp-crit">{crit}</div></div>'
        '<div class="lp-cell navy"><span class="lp-ico">document_scanner</span><h4>Document validation</h4>'
        '<p>Each upload is read and compared with the application the moment it arrives.</p><div class="lp-outs">'
        '<div class="lp-out ok"><span class="i">check_circle</span><div><b>Checks passed.</b> Carry on.</div></div>'
        '<div class="lp-out fix"><span class="i">error</span><div><b>Needs correction.</b> Shown before you submit.</div></div>'
        '<div class="lp-out rev"><span class="i">person_search</span><div><b>Unclear.</b> A case worker checks by hand.</div></div>'
        '</div></div>'
        '<div class="lp-cell w2 blue"><span class="lp-ico">timeline</span><h4>Application tracking</h4>'
        '<p>Follow every stage, see who must act next and answer correction requests in one place. '
        'Stage time limits come from the configuration.</p>'
        f'<div class="lp-track">{_journey(stages, 2, limits=True)}</div></div>'
        '</div>', unsafe_allow_html=True)


STEPS = [
    ("person_add", "Create a profile", "Enter your details once. Every check and application reuses them.", "Citizen"),
    ("fact_check", "Check and apply", "Screen eligibility, then complete one guided form that saves as you go.", "Citizen"),
    ("document_scanner", "Upload and verify", "Documents are checked straight away against the application.", "Rules"),
    ("how_to_reg", "Decision by a person", "Case workers investigate and supervisors decide, each with a recorded reason.", "Staff"),
]


def _how() -> None:
    _head("how-it-works", "From application to decision, without the guesswork",
          "The same application always gets the same result, because fixed rules check every step.", center=True)
    st.markdown('<div class="lp-steps">' + "".join(
        f'<div class="lp-step"><div class="dot" aria-hidden="true">{icon}</div><h4>{e(title)}</h4>'
        f'<p>{e(text)}</p><span class="who">{e(who)}</span></div>' for icon, title, text, who in STEPS) + '</div>',
        unsafe_allow_html=True)


CHAIN = [
    ("radar", "Detect", "Rules flag missed stage time limits, delays with no recorded reason and document mismatches.",
     "rule", "Rules"),
    ("lightbulb", "Suggest", "Each issue gets a suggested recovery step, and AI can draft a message for a person to edit.",
     "ai", "Rules and AI"),
    ("assignment_ind", "Act", "The assigned case worker investigates, requests corrections or escalates the case.",
     "person", "Case worker"),
    ("gavel", "Decide", "A supervisor approves, rejects or returns the proposal with a written reason.",
     "person", "Supervisor"),
]


def _recovery() -> None:
    left, right = st.columns([1, 1.05], gap="large", vertical_alignment="center")
    with left:
        st.markdown(
            '<div class="lp-sec lp-anchor" id="recovery" style="margin-bottom:0"><div class="lp-kicker">Application recovery</div>'
            '<h2 class="lp-h2">Stalled applications are found, explained and fixed</h2>'
            '<div class="lp-sub">Applications rarely fail loudly. They wait. The service watches for the signs and '
            'puts each one in front of the person who can act.</div></div>'
            '<ul class="lp-signals">'
            '<li><span class="i">schedule</span><div><b>Stage time limits</b><span>A stage that runs past its '
            'configured limit is flagged as overdue.</span></div></li>'
            '<li><span class="i">help</span><div><b>Delays with no reason</b><span>A pause with nothing recorded '
            'is raised separately, so it cannot hide.</span></div></li>'
            '<li><span class="i">difference</span><div><b>Document problems</b><span>Expired documents, wrong '
            'types and name or area mismatches are caught on upload.</span></div></li></ul>',
            unsafe_allow_html=True)
    with right:
        st.markdown('<div class="lp-chain">' + "".join(
            f'<div class="lp-link"><span class="n" aria-hidden="true">{icon}</span><div><b>{e(title)}</b>'
            f'<span>{e(text)}</span></div><span class="lp-tag {tone}">{e(who)}</span></div>'
            for icon, title, text, tone, who in CHAIN) + '</div>', unsafe_allow_html=True)


def _roles() -> None:
    _head("roles", "Choose how you use the service",
          "Citizens can create an account. Staff accounts are created by the department.", center=True)
    for column, (role, title, symbol, text) in zip(st.columns(len(ROLE_CARDS), gap="medium"), ROLE_CARDS):
        with column, st.container(border=True, key=f"role_card_{role}"):
            st.markdown(f'<div class="lp-role-top"><span class="lp-ico">{symbol}</span><h4>{e(title)}</h4>'
                        f'<p>{e(text)}</p></div><ul class="lp-role-list">'
                        + "".join(f"<li>{e(p)}</li>" for p in ROLE_POINTS[role]) + '</ul>', unsafe_allow_html=True)
            st.caption("Sign up or sign in with your mobile number or email." if role == "CITIZEN"
                       else "Staff sign-in. Staff accounts are not self-registered.")
            st.button(f"Enter as {title}", key=f"enter_{role}", type="primary",
                      width="stretch", on_click=enter_role, args=(role,))


def _why() -> None:
    st.markdown(
        '<div class="lp-sec"><div class="lp-why"><div>'
        '<h2 class="lp-quote">Support should not depend on <span>knowing who to ask.</span></h2>'
        '<div class="lp-sub" style="margin-top:.8rem">When rules are visible, documents are checked at once and every '
        'delay has an owner, people get an answer sooner and staff can show how each decision was reached.</div>'
        '<div class="lp-commit"><span><span class="i">visibility</span>Transparent</span>'
        '<span><span class="i">verified</span>Accountable</span><span><span class="i">accessibility_new</span>Accessible</span></div>'
        '</div><div class="lp-princ">'
        '<div class="rule"><span class="i">rule</span><b>Rules detect</b><p>Eligibility, document checks and delay limits '
        'are fixed rules with written reasons.</p></div>'
        '<div class="ai"><span class="i">auto_awesome</span><b>AI assists</b><p>Explains results and drafts messages from '
        'the rule findings. It never decides.</p></div>'
        '<div class="human"><span class="i">how_to_reg</span><b>People decide</b><p>Case workers and supervisors make every '
        'decision and record why.</p></div>'
        '</div></div></div>', unsafe_allow_html=True)


def _footer() -> None:
    st.markdown(
        '<footer><div class="lp-foot">'
        f'<div>{BRAND}<p>One place to discover schemes, check eligibility, verify documents and follow every '
        'application to a decision made by a person.</p></div>'
        '<div><h5>Platform</h5><ul><li><a href="#features">Scheme discovery</a></li><li><a href="#features">Eligibility '
        'screening</a></li><li><a href="#features">Document verification</a></li><li><a href="#recovery">Application '
        'recovery</a></li></ul></div>'
        '<div><h5>For</h5><ul><li><a href="#roles">Citizens</a></li><li><a href="#roles">Case workers</a></li>'
        '<li><a href="#roles">Supervisors</a></li></ul></div>'
        '<div><h5>Trust</h5><ul><li>Rule-based checks</li><li>AI clearly labelled</li><li>Full audit trail</li>'
        '<li>Role-based access</li></ul></div>'
        '</div><div class="lp-legal"><span>Welfare &amp; Community Support Eligibility Recovery Agent</span>'
        '<span>Schemes, people and documents shown here are fictional sample data, not a government service.</span>'
        '</div></footer>', unsafe_allow_html=True)


def render_landing() -> None:
    st.markdown(LANDING_CSS, unsafe_allow_html=True)
    facts = _facts()
    _hero(facts)
    with st.container(key="lp_body"):
        _overview(facts)
        _features(facts)
        _how()
        _recovery()
        _roles()
        _why()
        with st.container(key="lp_cta"):
            words, action = st.columns([2.4, 1], vertical_alignment="center")
            words.markdown('<div class="lp-cta-t">Is your application stuck?</div>'
                           '<p>Sign in to see what is holding it up and exactly what to do next.</p>',
                           unsafe_allow_html=True)
            action.button("Check my application", key="cta_bottom", type="primary", width="stretch",
                          icon=":material/arrow_forward:", on_click=enter_role, args=("CITIZEN",))
        _footer()
