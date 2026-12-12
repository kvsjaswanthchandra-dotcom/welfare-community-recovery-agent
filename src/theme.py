"""Design tokens and global CSS for the blue glassmorphism look.

The colours are also set in .streamlit/config.toml. Violet (AI) is used only for
AI-generated content, so a reader can tell AI, Python rules and human decisions apart.
Fonts load from Google Fonts when online; the fallback stacks work offline.
The old token names (--forest, --ivory ...) are kept so every page picks up the new palette.
"""

FOREST, FOREST_DEEP = "#2563EB", "#142B4A"          # primary blue, deep navy
TERRACOTTA, GOLD = "#D64545", "#D98E04"              # urgent (soft red), attention (amber)
IVORY, IVORY_LIGHT = "#EAF2FF", "#F8FBFF"            # page background, near-white
CHARCOAL, STONE, BORDER = "#172B4D", "#64748B", "#CBDCF7"
AI_VIOLET = "#5B4B8A"
SECONDARY, ACCENT = "#3B82F6", "#38BDF8"
GLASS, GLASS_STRONG = "rgba(255,255,255,0.65)", "rgba(255,255,255,0.82)"

HEADING_FONT = "'Inter', system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif"
BODY_FONT = "'Inter', system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif"

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
:root {{
  --forest:{FOREST}; --forest-deep:{FOREST_DEEP}; --terracotta:{TERRACOTTA}; --gold:{GOLD};
  --ivory:{IVORY}; --ivory-light:{IVORY_LIGHT}; --charcoal:{CHARCOAL}; --stone:{STONE};
  --border:{BORDER}; --ai:{AI_VIOLET};
  --secondary:{SECONDARY}; --accent:{ACCENT}; --glass:{GLASS}; --glass-strong:{GLASS_STRONG};
}}
html, body, [class*="st-"], .stApp {{ font-family:{BODY_FONT}; color:var(--charcoal); }}
/* Heading text sits in inner spans that would otherwise take the body font. */
h1 *:not([data-testid="stIconMaterial"]), h2 *:not([data-testid="stIconMaterial"]),
h3 *:not([data-testid="stIconMaterial"]) {{ font-family:inherit !important; }}
/* Keep the icon font: the rule above must not turn icon names into plain text. */
[data-testid="stIconMaterial"], span[class*="material-symbols"], .material-icons {{
  font-family:'Material Symbols Rounded','Material Symbols Outlined' !important; }}
/* Streamlit 1.5x+ draws :material/x: as span[role=img]. Keep its icon font inside headings (e.g. the role cards). */
h1 [role="img"][translate="no"], h2 [role="img"][translate="no"], h3 [role="img"][translate="no"],
h4 [role="img"][translate="no"] {{ font-family:'Material Symbols Rounded','Material Symbols Outlined' !important; }}
[class*="st-key-role_card"] h2 [role="img"] {{ font-size:2.1rem; color:var(--forest); }}
h1, h2, h3, .serif {{ font-family:{HEADING_FONT} !important; color:var(--forest-deep);
  letter-spacing:-.01em; font-weight:600; }}
h1 {{ font-size:2rem !important; margin-bottom:.2rem; }}
h2 {{ font-size:1.4rem !important; margin-top:1.4rem; }}
h3 {{ font-size:1.05rem !important; margin-top:1.1rem; }}
.stApp {{ background:var(--ivory); }}
.block-container {{ padding-top:2rem; max-width:1240px; }}
[data-testid="stHeader"] {{ background:transparent; }}
a {{ color:var(--forest); }}
:focus-visible {{ outline:3px solid var(--gold) !important; outline-offset:2px; }}

/* Sidebar */
[data-testid="stSidebar"] {{ background:var(--forest-deep); border-right:none; }}
[data-testid="stSidebar"] * {{ color:var(--ivory-light); }}
[data-testid="stSidebar"] [data-baseweb="select"] *, [data-testid="stSidebar"] [data-testid="stSelectbox"] [role="combobox"] *, [data-testid="stSidebar"] [data-testid="stSelectbox"] input {{ color:var(--charcoal) !important;
  -webkit-text-fill-color:var(--charcoal) !important; opacity:1 !important; }}
[data-testid="stSidebar"] hr {{ border-color:rgba(241,233,216,.2); }}
[data-testid="stSidebar"] .stButton {{ margin-bottom:-.55rem; }}
[data-testid="stSidebar"] .stButton button {{ justify-content:flex-start; border-radius:8px;
  padding:.45rem .75rem; min-height:2.3rem; }}
[data-testid="stSidebar"] .stButton button > div {{ justify-content:flex-start; gap:.6rem; }}
[data-testid="stSidebar"] button[data-testid="stBaseButton-tertiary"]:hover {{
  background:rgba(241,233,216,.12); }}
[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] {{
  background:var(--gold); color:var(--forest-deep); border-color:var(--gold); font-weight:600; }}
[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] * {{ color:var(--forest-deep); }}
[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"] {{
  background:transparent; border-color:rgba(241,233,216,.4); }}
.brand {{ display:flex; align-items:center; gap:.7rem; margin:-.4rem 0 1rem; }}
.brand-mark {{ display:inline-flex; align-items:center; justify-content:center; width:2.4rem;
  height:2.4rem; border-radius:10px; background:var(--gold); color:var(--forest-deep) !important;
  font-family:{HEADING_FONT}; font-weight:600; font-size:1rem; }}
.brand-name {{ font-family:{HEADING_FONT}; font-weight:600; font-size:1.05rem; line-height:1.2; }}
.brand-sub {{ opacity:.75; font-size:.76rem; }}
.nav-label, .section-label {{ font-size:.72rem; font-weight:600; text-transform:uppercase;
  letter-spacing:.08em; color:var(--stone); margin:1rem 0 .2rem .2rem; }}
[data-testid="stSidebar"] .nav-label {{ color:var(--gold); }}

/* Buttons, inputs, cards */
.stButton button[data-testid="stBaseButton-primary"], .stFormSubmitButton button {{
  background:var(--forest); border-color:var(--forest); color:var(--ivory-light); }}
.stButton button[data-testid="stBaseButton-primary"]:hover {{ background:var(--forest-deep); }}
button[data-testid="stBaseButton-primary"] *, .stFormSubmitButton button * {{ color:var(--ivory-light) !important; }}
.stButton button {{ border-radius:8px; }}


[data-testid="stMetricValue"] {{ color:var(--forest); font-family:{HEADING_FONT}; font-size:1.7rem; }}
[data-testid="stMetricValue"] * {{ white-space:normal !important; overflow:visible !important;
  text-overflow:clip !important; line-height:1.15; }}
[data-testid="stMetricLabel"] {{ color:var(--stone); }}
.stCaption, [data-testid="stCaptionContainer"] {{ color:var(--stone) !important; opacity:1 !important; }}
[data-testid="stHeading"] h1, [data-testid="stHeading"] h2, [data-testid="stHeading"] h3,
[data-testid="stMarkdownContainer"] h1, [data-testid="stMarkdownContainer"] h2,
[data-testid="stMarkdownContainer"] h3, .stApp h1, .stApp h2, .stApp h3, [data-testid="stMetricValue"] * {{ font-family:{HEADING_FONT} !important; }}

/* Hero */
.hero {{ background:var(--forest); color:var(--ivory-light); border-radius:16px;
  padding:2.6rem 2.4rem; margin-bottom:1.4rem; }}
.hero h1, .hero h1 * {{ color:var(--ivory-light) !important; font-size:2.6rem !important; line-height:1.15;
  margin:.3rem 0 .8rem; }}
.hero p {{ color:var(--ivory); max-width:46rem; font-size:1.05rem; line-height:1.55; }}
.hero .eyebrow {{ color:var(--gold); font-size:.78rem; letter-spacing:.12em;
  text-transform:uppercase; font-weight:600; }}
.hero-facts {{ display:flex; flex-wrap:wrap; gap:.6rem; margin-top:1.2rem; }}
.hero-fact {{ border:1px solid rgba(241,233,216,.35); border-radius:999px; padding:.3rem .8rem;
  font-size:.85rem; }}

/* Role cards: each role gets its own top-border tone */
[class*="st-key-role_card_"] {{ border-top:5px solid var(--forest) !important; }}
.st-key-role_card_CITIZEN {{ border-top-color:var(--forest) !important; }}
.st-key-role_card_CASE_WORKER {{ border-top-color:var(--secondary) !important; }}
.st-key-role_card_SUPERVISOR {{ border-top-color:var(--accent) !important; }}
.role-icon {{ font-size:2rem; }}
.role-title {{ font-family:{HEADING_FONT}; font-size:1.3rem; font-weight:600;
  color:var(--forest-deep); margin:.2rem 0; }}
.role-text {{ color:var(--stone); font-size:.92rem; min-height:6.4rem; }}

/* Badges */
.badge {{ display:inline-flex; align-items:center; gap:.3rem; padding:.12rem .6rem;
  border-radius:999px; font-size:.78rem; font-weight:600; border:1px solid transparent;
  white-space:nowrap; }}
.badge-forest {{ background:#DBEAFE; color:#1E3A8A; border-color:#BFDBFE; }}
.badge-terracotta {{ background:#FDE2E2; color:#8A2222; border-color:#F6BDBD; }}
.badge-gold {{ background:#FEF0CC; color:#7A4E00; border-color:#F5D88A; }}
.badge-stone {{ background:#E8EEF8; color:#334155; border-color:var(--border); }}
.badge-ai {{ background:#E7E2F2; color:var(--ai); border-color:#C9BFE3; }}

/* Panels: rule (Python), AI, human */
.panel {{ border-radius:12px; padding:.9rem 1rem; margin:.5rem 0; background:var(--glass);
  border:1px solid var(--border); }}
.panel-head {{ display:flex; align-items:center; gap:.5rem; font-weight:600; font-size:.82rem;
  text-transform:uppercase; letter-spacing:.06em; margin-bottom:.4rem; }}
.panel-foot {{ margin-top:.6rem; font-size:.75rem; color:var(--stone); }}
.panel-rule {{ border-left:5px solid var(--forest); }}
.panel-rule .panel-head {{ color:var(--forest); }}
.panel-ai {{ background:#F3F0FA; border:1.5px dashed var(--ai); }}
.panel-ai .panel-head {{ color:var(--ai); }}
.panel-human {{ background:var(--forest); color:var(--ivory-light); border-color:var(--forest); }}
.panel-human .panel-head {{ color:var(--gold); }}
.panel-human .panel-foot {{ color:var(--ivory); }}
.meter {{ height:6px; background:#D8D0EA; border-radius:4px; overflow:hidden; margin-top:.3rem; }}
.meter > span {{ display:block; height:100%; background:var(--ai); }}

/* Stat card, case card, timeline, checklist */
.stat {{ background:var(--glass); border:1px solid var(--border); border-radius:12px;
  padding:.8rem 1rem; }}
.stat-value {{ font-family:{HEADING_FONT}; font-size:1.9rem; color:var(--forest); line-height:1.1; }}
.stat-label {{ color:var(--stone); font-size:.82rem; }}
.case-card {{ background:var(--glass); border:1px solid var(--border); border-radius:12px;
  padding:.7rem .9rem; margin:.4rem 0; border-left:6px solid var(--stone); }}
.case-card.p1 {{ border-left-color:var(--terracotta); }}
.case-card.p2 {{ border-left-color:var(--gold); }}
.case-card.p3 {{ border-left-color:var(--forest); }}
.case-title {{ font-weight:600; }}
.case-meta {{ color:var(--stone); font-size:.82rem; }}
.timeline {{ border-left:2px solid var(--border); margin-left:.5rem; padding-left:1rem; }}
.tl-item {{ position:relative; padding:.25rem 0 .8rem; }}
.tl-item::before {{ content:""; position:absolute; left:-1.37rem; top:.55rem; width:.7rem;
  height:.7rem; border-radius:50%; background:var(--stone); border:2px solid var(--ivory); }}
.tl-item.current::before {{ background:var(--accent); }}
.tl-item.done::before {{ background:var(--forest); }}
.tl-when {{ color:var(--stone); font-size:.78rem; }}
.check {{ display:flex; gap:.6rem; padding:.5rem 0; border-bottom:1px solid var(--border); }}
.check-box {{ width:1.1rem; height:1.1rem; border:2px solid var(--stone); border-radius:4px;
  flex:none; margin-top:.2rem; }}
.check.done .check-box {{ background:var(--forest); border-color:var(--forest); }}
.empty {{ text-align:center; padding:2rem 1rem; color:var(--stone); border:1px dashed var(--border);
  border-radius:12px; }}
.scheme-icon {{ display:inline-flex; align-items:center; justify-content:center; width:2.6rem;
  height:2.6rem; border-radius:10px; background:var(--ivory); font-size:1.4rem; }}
.scheme-for {{ color:var(--stone); font-size:.9rem; }}

@media (max-width: 768px) {{
  .hero {{ padding:1.6rem 1.2rem; }} .hero h1 {{ font-size:1.8rem !important; }}
  .role-text {{ min-height:0; }}
}}

/* ===== Blue glass layer (loaded last, so it wins) ===== */
.stApp {{ background:
  radial-gradient(900px 520px at 8% -8%, rgba(56,189,248,.32), transparent 60%),
  radial-gradient(800px 560px at 100% 0%, rgba(37,99,235,.20), transparent 60%),
  radial-gradient(700px 600px at 50% 110%, rgba(59,130,246,.16), transparent 60%),
  linear-gradient(180deg, #EAF2FF 0%, #E3EEFF 100%); background-attachment:fixed; }}
.block-container {{ padding:2rem 2rem 3rem; max-width:1280px; }}
h1, h2, h3, .serif {{ letter-spacing:-.02em; font-weight:700; color:var(--forest-deep); }}
h1 {{ font-size:1.85rem !important; }}
h2 {{ font-size:1.3rem !important; }}
h3 {{ font-size:1.05rem !important; }}
:focus-visible {{ outline:3px solid var(--accent) !important; outline-offset:2px; }}

/* Sidebar: deep navy glass, fixed width on desktop */
[data-testid="stSidebar"] {{ background:linear-gradient(180deg, #142B4A 0%, #1B3A66 100%);
  border-right:1px solid rgba(255,255,255,.12); }}
@media (min-width: 992px) {{ [data-testid="stSidebar"][aria-expanded="true"] {{ min-width:292px !important; max-width:292px !important; width:292px !important; }} }}
[data-testid="stSidebar"] * {{ color:#F1F6FF; }}
[data-testid="stSidebar"] hr {{ border-color:rgba(255,255,255,.16); }}
[data-testid="stSidebar"] button[data-testid="stBaseButton-tertiary"]:hover {{ background:rgba(255,255,255,.10); }}
[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] {{
  background:rgba(255,255,255,.16); color:#fff; border:1px solid rgba(255,255,255,.35);
  backdrop-filter:blur(8px); font-weight:600; box-shadow:inset 3px 0 0 var(--accent); }}
[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] * {{ color:#fff; }}
[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"] {{ background:rgba(255,255,255,.06); border-color:rgba(255,255,255,.3); }}
[data-testid="stSidebar"] .nav-label {{ color:var(--accent); }}
[data-testid="stSidebar"] .stButton button[data-testid="stBaseButton-secondary"] {{ background:rgba(255,255,255,.10);
  border:1px solid rgba(255,255,255,.35); color:#fff; box-shadow:none; }}
[data-testid="stSidebar"] .stButton button[data-testid="stBaseButton-secondary"]:hover {{ background:rgba(255,255,255,.2); color:#fff; border-color:#fff; }}
[data-testid="stSidebar"] .stButton button[data-testid="stBaseButton-secondary"] * {{ color:#fff; }}
.brand-mark {{ background:linear-gradient(135deg, var(--secondary), var(--accent)); color:#fff !important; border-radius:12px;
  box-shadow:0 4px 14px rgba(37,99,235,.35); }}
.brand-name {{ font-weight:700; letter-spacing:-.01em; }}

/* Glass surfaces */
div[data-testid="stVerticalBlockBorderWrapper"], [data-testid="stMetric"], .stat, .panel, .case-card, .outcome, .check-card {{
  background:var(--glass); -webkit-backdrop-filter:blur(14px) saturate(140%); backdrop-filter:blur(14px) saturate(140%);
  border:1px solid rgba(255,255,255,.75) !important; border-radius:16px;
  box-shadow:0 8px 28px rgba(20,43,74,.09), inset 0 1px 0 rgba(255,255,255,.8); }}
div[data-testid="stVerticalBlockBorderWrapper"]:hover, .stat:hover {{ box-shadow:0 12px 34px rgba(37,99,235,.14), inset 0 1px 0 rgba(255,255,255,.9); }}
div[data-testid="stVerticalBlockBorderWrapper"], .stat, .panel {{ transition:box-shadow .2s ease, transform .2s ease; }}
.stat {{ padding:1rem 1.1rem; height:100%; min-height:5.6rem; }}
.stat-value {{ font-weight:700; color:var(--forest); font-size:1.8rem; }}
.stat-label {{ color:var(--stone); font-size:.82rem; font-weight:500; }}
.stat-value.long {{ font-size:1.15rem; line-height:1.3; overflow-wrap:anywhere; padding:.25rem 0; }}
[data-testid="stHorizontalBlock"] {{ align-items:stretch; gap:1rem; }}
[data-testid="stColumn"] > [data-testid="stVerticalBlock"] {{ height:100%; }}
.panel-ai {{ background:rgba(243,240,250,.78); border:1.5px dashed var(--ai) !important; }}
.panel-human {{ background:linear-gradient(135deg, #1D4ED8, #2563EB); color:#fff; border-color:rgba(255,255,255,.4) !important; }}
.panel-human .panel-head {{ color:#BAE6FD; }}
.panel-rule {{ border-left:5px solid var(--forest) !important; }}
.empty {{ background:rgba(255,255,255,.45); border:1px dashed #9DB8E8; border-radius:16px; }}

.outcome.forest {{ border-left:6px solid var(--forest) !important; }}
.outcome.terracotta {{ border-left:6px solid var(--terracotta) !important; }}
.outcome.gold {{ border-left:6px solid var(--gold) !important; }}
.case-card.p1 {{ border-left:6px solid var(--terracotta) !important; }}
.case-card.p2 {{ border-left:6px solid var(--gold) !important; }}
.case-card.p3 {{ border-left:6px solid var(--forest) !important; }}

/* Hero */
.hero {{ background:linear-gradient(135deg, #142B4A 0%, #1D4ED8 55%, #2E7DEB 100%); border-radius:24px;
  padding:2.8rem 2.6rem; box-shadow:0 20px 50px rgba(20,43,74,.28); position:relative; overflow:hidden; }}
.hero::after {{ content:""; position:absolute; right:-80px; top:-80px; width:320px; height:320px; border-radius:50%;
  background:radial-gradient(circle, rgba(56,189,248,.45), transparent 65%); pointer-events:none; }}
.hero h1, .hero h1 * {{ font-size:2.5rem !important; font-weight:700; letter-spacing:-.025em; }}
.hero p {{ color:#DCEBFF; }}
.hero .eyebrow {{ color:#7DD3FC; }}
.hero-fact {{ background:rgba(255,255,255,.12); border:1px solid rgba(255,255,255,.35); -webkit-backdrop-filter:blur(8px); backdrop-filter:blur(8px); }}

/* Role cards */
[class*="st-key-role_card_"] {{ border-top:4px solid var(--forest) !important; min-height:100%; }}
[class*="st-key-role_card_"]:hover {{ transform:translateY(-3px); }}
.role-title {{ font-weight:700; color:var(--forest-deep); font-size:1.25rem; }}
.role-text {{ color:var(--stone); min-height:5.4rem; }}
[class*="st-key-role_card"] h2 [role="img"] {{ color:#fff; background:linear-gradient(135deg, var(--secondary), var(--accent));
  border-radius:14px; padding:.55rem; font-size:1.7rem; box-shadow:0 6px 16px rgba(37,99,235,.3); }}

/* Buttons */
.stButton button, .stDownloadButton button, .stFormSubmitButton button {{ border-radius:12px; font-weight:600; transition:all .18s ease; }}
.stButton button[data-testid="stBaseButton-primary"], .stFormSubmitButton button {{
  background:linear-gradient(135deg, #2563EB, #3B82F6); border:none; color:#fff; box-shadow:0 6px 16px rgba(37,99,235,.28); }}
.stButton button[data-testid="stBaseButton-primary"]:hover, .stFormSubmitButton button:hover {{
  background:linear-gradient(135deg, #1D4ED8, #2563EB); transform:translateY(-1px); box-shadow:0 10px 22px rgba(37,99,235,.34); }}
.stButton button[data-testid="stBaseButton-secondary"] {{ background:var(--glass-strong); border:1px solid var(--border); color:var(--forest-deep); }}
.stButton button[data-testid="stBaseButton-secondary"]:hover {{ border-color:var(--forest); color:var(--forest); background:#fff; }}

/* Inputs */
[data-baseweb="input"], [data-baseweb="textarea"], [data-baseweb="select"] > div {{ background:rgba(255,255,255,.85) !important;
  border-radius:12px !important; border-color:var(--border) !important; }}
[data-baseweb="input"]:focus-within, [data-baseweb="textarea"]:focus-within {{ border-color:var(--forest) !important; box-shadow:0 0 0 3px rgba(37,99,235,.18); }}
label, [data-testid="stWidgetLabel"] p {{ color:var(--charcoal); font-weight:500; }}
[data-testid="stTabs"] [role="tab"] {{ font-weight:600; }}
[data-testid="stTabs"] [role="tab"][aria-selected="true"] {{ color:var(--forest); }}
[data-testid="stDataFrame"], [data-testid="stTable"] {{ border-radius:14px; overflow:hidden; border:1px solid var(--border); background:var(--glass-strong); }}
[data-testid="stAlert"] {{ border-radius:14px; }}

@media (max-width: 768px) {{
  .block-container {{ padding:1.2rem .9rem 2.5rem; }}
  .hero {{ padding:1.8rem 1.3rem; border-radius:20px; }} .hero h1, .hero h1 * {{ font-size:1.75rem !important; }}
  [data-testid="stHorizontalBlock"] {{ gap:.6rem; }}
}}
</style>
"""
