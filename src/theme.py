"""Design system: colour tokens for a light and a dark theme, and the global CSS built from them.

Every component reads CSS custom properties (var(--...)), so switching theme only swaps the
palette below. The older token names (--forest, --ivory, --stone ...) are mapped onto the new
palette, so pages written before the redesign adapt to both themes without edits.

Colour roles
  primary (deep teal)  actions, links, Python rule results
  ai (violet)          only for AI-generated content, so AI is never mistaken for a rule or a person
  danger / warning / success / info   statuses; a text label always carries the meaning too
The sidebar and the landing hero stay deep navy in both themes. Fonts load from Google Fonts when
online; the fallback stacks work offline. Motion is reduced when the visitor asks for that.
"""

from string import Template

THEMES = ("light", "dark")

LIGHT = {
    "bg": "#F3F6FA", "bg_glow": "rgba(13,148,136,.09)", "surface": "#FFFFFF", "surface_2": "#F1F5F9",
    "surface_3": "#E8EEF6", "border": "#E2E8F0", "border_strong": "#CBD5E1",
    "text": "#0F172A", "text_2": "#334155", "muted": "#5B6B82", "heading": "#0B1B33",
    "primary": "#0F766E", "primary_hover": "#115E59", "primary_soft": "#D5F5EF", "primary_ink": "#0F5F59",
    "on_primary": "#FFFFFF", "accent": "#0E7490", "accent_soft": "#D6F3F9",
    "success": "#15803D", "success_soft": "#DCFCE7", "warning": "#A15C07", "warning_soft": "#FEF3C7",
    "danger": "#B91C1C", "danger_soft": "#FEE2E2", "info": "#1D4ED8", "info_soft": "#DBEAFE",
    "ai": "#6D28D9", "ai_soft": "#EDE9FE", "neutral_soft": "#EEF2F7", "neutral_ink": "#334155",
    "input_bg": "#FFFFFF", "overlay": "rgba(15,23,42,.45)",
    "bg_glow_2": "rgba(56,130,246,.07)", "bg_glow_3": "rgba(148,163,233,.06)",
    "glass": "rgba(255,255,255,.72)", "glass_border": "rgba(203,213,225,.7)", "glass_hi": "rgba(255,255,255,.9)",
    "shadow": "0 1px 2px rgba(15,23,42,.05), 0 6px 20px rgba(15,23,42,.06)",
    "shadow_hover": "0 2px 6px rgba(15,23,42,.07), 0 16px 36px rgba(15,23,42,.11)",
    "grid_filter": "none", "scheme": "light",
}

DARK = {
    "bg": "#060D1A", "bg_glow": "rgba(45,212,191,.06)", "surface": "#0C1628", "surface_2": "#111E34",
    "surface_3": "#17263F", "border": "#1E2F4A", "border_strong": "#2B4062",
    "text": "#E6EDF7", "text_2": "#B8C5D8", "muted": "#8D9CB4", "heading": "#F5F8FC",
    "primary": "#2DD4BF", "primary_hover": "#5EEAD4", "primary_soft": "rgba(45,212,191,.15)", "primary_ink": "#5EEAD4",
    "on_primary": "#032B26", "accent": "#38BDF8", "accent_soft": "rgba(56,189,248,.15)",
    "success": "#4ADE80", "success_soft": "rgba(74,222,128,.14)", "warning": "#FBBF24", "warning_soft": "rgba(251,191,36,.14)",
    "danger": "#F87171", "danger_soft": "rgba(248,113,113,.15)", "info": "#7AB4FF", "info_soft": "rgba(96,165,250,.15)",
    "ai": "#C4B5FD", "ai_soft": "rgba(167,139,250,.15)", "neutral_soft": "rgba(148,163,184,.14)", "neutral_ink": "#CBD5E1",
    "input_bg": "#0A1424", "overlay": "rgba(2,6,15,.7)",
    "bg_glow_2": "rgba(56,130,246,.07)", "bg_glow_3": "rgba(45,212,191,.03)",
    "glass": "rgba(14,26,46,.72)", "glass_border": "rgba(43,64,98,.7)", "glass_hi": "rgba(255,255,255,.05)",
    "shadow": "0 1px 2px rgba(0,0,0,.35), 0 8px 24px rgba(0,0,0,.28)",
    "shadow_hover": "0 2px 6px rgba(0,0,0,.4), 0 18px 40px rgba(0,0,0,.38)",
    # Streamlit draws tables on a canvas in its own (light) theme; this turns them dark and keeps text readable.
    "grid_filter": "invert(.92) hue-rotate(180deg) saturate(1.1)", "scheme": "dark",
}

PALETTES = {"light": LIGHT, "dark": DARK}

# Colours that do not change with the theme.
NAVY, NAVY_2, TEAL = "#071A33", "#0A2A3F", "#0D9488"
FOREST, FOREST_DEEP = LIGHT["primary"], LIGHT["heading"]  # older names, still imported in places
HEADING_FONT = "'Plus Jakarta Sans', 'Inter', system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif"
BODY_FONT = "'Inter', system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif"

_CSS = Template(r"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Plus+Jakarta+Sans:wght@600;700;800&display=swap');
:root {
  color-scheme: $scheme;
  --bg:$bg; --bg-glow:$bg_glow; --surface:$surface; --surface-2:$surface_2; --surface-3:$surface_3;
  --border:$border; --border-strong:$border_strong; --text:$text; --text-2:$text_2; --muted:$muted;
  --heading:$heading; --primary:$primary; --primary-hover:$primary_hover; --primary-soft:$primary_soft;
  --primary-ink:$primary_ink; --on-primary:$on_primary; --accent:$accent; --accent-soft:$accent_soft;
  --success:$success; --success-soft:$success_soft; --warning:$warning; --warning-soft:$warning_soft;
  --danger:$danger; --danger-soft:$danger_soft; --info:$info; --info-soft:$info_soft;
  --ai:$ai; --ai-soft:$ai_soft; --neutral-soft:$neutral_soft; --neutral-ink:$neutral_ink;
  --input-bg:$input_bg; --bg-glow-2:$bg_glow_2; --bg-glow-3:$bg_glow_3; --overlay:$overlay; --shadow:$shadow; --shadow-hover:$shadow_hover;
  --navy:$navy; --navy-2:$navy_2; --teal:$teal;
  --radius:16px; --radius-sm:12px; --radius-lg:22px;
  --font-body:$body_font; --font-heading:$heading_font;
  /* Older names used across the pages, mapped onto the palette. */
  --forest:var(--primary); --forest-deep:var(--heading); --terracotta:var(--danger); --gold:var(--warning);
  --ivory:var(--bg); --ivory-light:var(--surface); --charcoal:var(--text); --stone:var(--muted);
  --secondary:var(--accent); --glass:$glass; --glass-strong:var(--surface); --glass-border:$glass_border; --glass-hi:$glass_hi;
}

/* ---------- Base ---------- */
html, body, .stApp, [class*="st-"] { font-family:var(--font-body); }
.stApp { background:
    radial-gradient(1000px 560px at 100% -8%, var(--bg-glow), transparent 62%),
    radial-gradient(900px 620px at -10% 110%, var(--bg-glow-2), transparent 60%),
    radial-gradient(700px 420px at 45% 40%, var(--bg-glow-3), transparent 70%), var(--bg);
  background-attachment:fixed; color:var(--text); }
/* Zero-specificity text colour (:where), so any component's own colour wins over it. */
:where(.stApp, .stApp [data-testid="stMarkdownContainer"], .stApp [data-testid="stMarkdownContainer"] p,
  .stApp [data-testid="stText"], .stApp .stText, .stApp [data-testid="stWidgetLabel"], .stApp [data-testid="stWidgetLabel"] p,
  .stApp label, .stApp [data-testid="stCheckbox"] p, .stApp [data-testid="stRadio"] p, .stApp li, .stApp dd, .stApp dt,
  .stApp [data-testid="stExpander"] summary p) { color:var(--text); }
.stApp [data-testid="stMarkdownContainer"] strong, .stApp b { color:inherit; }
.stApp [data-testid="stCaptionContainer"], .stApp [data-testid="stCaptionContainer"] p, .stApp .stCaption,
.stApp small { color:var(--muted) !important; opacity:1 !important; }
.stApp a { color:var(--primary); text-decoration-color:color-mix(in srgb, var(--primary) 40%, transparent); }
.stApp a:hover { color:var(--primary-hover); }
.stApp code { background:var(--surface-2); color:var(--primary-ink); border-radius:6px; padding:.08rem .35rem; }
.stApp hr { border-color:var(--border) !important; }
::selection { background:color-mix(in srgb, var(--primary) 30%, transparent); }
:focus-visible { outline:3px solid var(--accent) !important; outline-offset:2px; border-radius:6px; }
[data-testid="stHeader"] { background:transparent; }
[data-testid="stToolbar"] * { color:var(--muted); }
[data-testid="stDecoration"] { display:none; }
.block-container { padding:1.6rem 2.2rem 3.5rem; max-width:1320px; }
[data-testid="stMain"] .block-container > div { animation:wr-rise .35s ease both; }
@keyframes wr-rise { from { opacity:0; transform:translateY(6px); } to { opacity:1; transform:none; } }
@media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation:none !important; transition:none !important; } }

/* Headings: the font rule must not touch the icon font inside headings. */
h1, h2, h3, h4, .serif { font-family:var(--font-heading) !important; color:var(--heading) !important;
  letter-spacing:-.02em; font-weight:700; }
h1 *:not([role="img"]):not([data-testid="stIconMaterial"]), h2 *:not([role="img"]):not([data-testid="stIconMaterial"]),
h3 *:not([role="img"]):not([data-testid="stIconMaterial"]) { font-family:inherit !important; color:inherit !important; }
[data-testid="stIconMaterial"], [data-testid="stMetricIcon"], span[class*="material-symbols"], .material-icons, [role="img"][translate="no"] {
  font-family:'Material Symbols Rounded','Material Symbols Outlined' !important; }
h1 { font-size:1.9rem !important; line-height:1.15 !important; margin-bottom:.15rem; }
h2 { font-size:1.3rem !important; margin-top:1.3rem; }
h3 { font-size:1.08rem !important; margin-top:1rem; }
[data-testid="stHeadingWithActionElements"] a, h1 a, h2 a, h3 a { display:none !important; }  /* no anchor icons */
.section-label, .nav-label { font-size:.72rem; font-weight:700; text-transform:uppercase; letter-spacing:.1em;
  color:var(--primary); margin:.2rem 0 .25rem; }

/* ---------- Sidebar: deep navy in both themes ---------- */
.stApp [data-testid="stSidebar"] { background:linear-gradient(185deg, #071A33 0%, #08233A 60%, #0A2E3D 100%);
  border-right:1px solid rgba(148,163,184,.14); }
@media (min-width: 992px) { .stApp [data-testid="stSidebar"][aria-expanded="true"] { min-width:288px !important;
  max-width:288px !important; width:288px !important; } }
.stApp [data-testid="stSidebar"], .stApp [data-testid="stSidebar"] * { color:#DCE6F2; }
.stApp [data-testid="stSidebar"] [data-testid="stCaptionContainer"], .stApp [data-testid="stSidebar"] [data-testid="stCaptionContainer"] * {
  color:#93A4BC !important; }
.stApp [data-testid="stSidebar"] hr { border-color:rgba(148,163,184,.18) !important; }
.stApp [data-testid="stSidebar"] .nav-label { color:#5EEAD4; margin:1.1rem 0 .35rem .35rem; }
.stApp [data-testid="stSidebar"] .stButton { margin-bottom:-.6rem; }
.stApp [data-testid="stSidebar"] .stButton button { justify-content:flex-start; border-radius:10px; padding:.5rem .8rem;
  min-height:2.45rem; box-shadow:none !important; transform:none !important; }
.stApp [data-testid="stSidebar"] .stButton button > div { justify-content:flex-start; gap:.65rem; }
.stApp [data-testid="stSidebar"] button[data-testid="stBaseButton-tertiary"] { color:#C3D0E0 !important; }
.stApp [data-testid="stSidebar"] button[data-testid="stBaseButton-tertiary"]:hover { background:rgba(148,163,184,.12) !important; }
.stApp [data-testid="stSidebar"] button[data-testid="stBaseButton-tertiary"]:hover * { color:#FFFFFF !important; }
.stApp [data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] { background:rgba(45,212,191,.16) !important;
  border:1px solid rgba(45,212,191,.35) !important; box-shadow:inset 3px 0 0 #2DD4BF !important; }
.stApp [data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] * { color:#FFFFFF !important; font-weight:600; }
.stApp [data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"] { background:rgba(148,163,184,.08) !important;
  border:1px solid rgba(148,163,184,.28) !important; }
.stApp [data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"]:hover { background:rgba(148,163,184,.18) !important;
  border-color:rgba(226,232,240,.5) !important; }
.stApp [data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"] * { color:#E2E8F0 !important; }
.stApp [data-testid="stSidebar"] [data-baseweb="select"] > div, .stApp [data-testid="stSidebar"] [data-baseweb="input"] {
  background:rgba(148,163,184,.1) !important; border-color:rgba(148,163,184,.3) !important; }
.stApp [data-testid="stSidebar"] [data-baseweb="select"] *, .stApp [data-testid="stSidebar"] input { color:#F1F5F9 !important;
  -webkit-text-fill-color:#F1F5F9 !important; }
.stApp [data-testid="stSidebar"] [data-testid="stVerticalBlockBorderWrapper"], .stApp [data-testid="stSidebar"] .stat {
  background:rgba(148,163,184,.07) !important; border-color:rgba(148,163,184,.2) !important; box-shadow:none !important; }
.stApp [data-testid="stSidebar"] .badge { background:rgba(148,163,184,.16) !important; color:#E2E8F0 !important;
  border-color:rgba(148,163,184,.3) !important; }
[data-testid="stSidebarCollapseButton"] *, [data-testid="stSidebarHeader"] * { color:#C3D0E0 !important; }

.stApp [data-testid="stSidebar"] [data-testid="stProgress"] [data-testid="stMarkdownContainer"] { background:transparent !important; }
.stApp [data-testid="stSidebar"] [data-testid="stProgressBarTrack"] { background:rgba(148,163,184,.2) !important; }
/* Brand mark (sidebar, headers, landing) */
.brand { display:flex; align-items:center; gap:.7rem; margin:-.2rem 0 1rem; }
.brand-mark { display:inline-flex; align-items:center; justify-content:center; width:2.4rem; height:2.4rem; flex:none;
  border-radius:12px; background:linear-gradient(140deg, #14B8A6 0%, #0E7490 100%); color:#FFFFFF !important;
  font-family:var(--font-heading); font-weight:800; font-size:.95rem; letter-spacing:.02em;
  box-shadow:0 6px 18px rgba(13,148,136,.35), inset 0 1px 0 rgba(255,255,255,.25); }
.brand-name { font-family:var(--font-heading); font-weight:700; font-size:1.02rem; line-height:1.2; letter-spacing:-.01em; }
.brand-sub { opacity:.8; font-size:.76rem; }
.user-chip { display:flex; align-items:center; gap:.65rem; padding:.6rem .7rem; border-radius:12px;
  background:rgba(148,163,184,.08); border:1px solid rgba(148,163,184,.18); margin:.2rem 0 .6rem; }
.user-chip .avatar { width:2.1rem; height:2.1rem; border-radius:50%; display:inline-flex; align-items:center;
  justify-content:center; background:linear-gradient(140deg,#0EA5E9,#14B8A6); color:#fff !important; font-weight:700;
  font-size:.82rem; flex:none; }
.user-chip .who { font-size:.86rem; font-weight:600; line-height:1.2; color:#F1F5F9 !important; }
.user-chip .role { font-size:.72rem; color:#93A4BC !important; }

/* ---------- Buttons ---------- */
.stButton button, .stDownloadButton button, .stFormSubmitButton button, [data-testid="stPopover"] button {
  border-radius:var(--radius-sm); font-weight:600; transition:background .18s ease, border-color .18s ease,
  box-shadow .18s ease, transform .18s ease, color .18s ease; }
:is(.stApp, .stDialog) button[data-testid="stBaseButton-primary"], :is(.stApp, .stDialog) .stFormSubmitButton button,
:is(.stApp, .stDialog) button[data-testid="stBaseButton-primaryFormSubmit"] {
  background:var(--primary); border:1px solid var(--primary); color:var(--on-primary);
  box-shadow:0 1px 2px rgba(15,23,42,.12), 0 6px 16px color-mix(in srgb, var(--primary) 28%, transparent); }
:is(.stApp, .stDialog) button[data-testid="stBaseButton-primary"] *, :is(.stApp, .stDialog) .stFormSubmitButton button *,
:is(.stApp, .stDialog) button[data-testid="stBaseButton-primaryFormSubmit"] * { color:var(--on-primary) !important; }
:is(.stApp, .stDialog) button[data-testid="stBaseButton-primary"]:hover, :is(.stApp, .stDialog) .stFormSubmitButton button:hover,
:is(.stApp, .stDialog) button[data-testid="stBaseButton-primaryFormSubmit"]:hover {
  background:var(--primary-hover); border-color:var(--primary-hover); transform:translateY(-1px);
  box-shadow:0 2px 4px rgba(15,23,42,.14), 0 10px 22px color-mix(in srgb, var(--primary) 34%, transparent); }
:is(.stApp, .stDialog) button[data-testid="stBaseButton-secondary"], :is(.stApp, .stDialog) button[data-testid="stBaseButton-secondaryFormSubmit"],
.stApp [data-testid="stPopover"] button, :is(.stApp, .stDialog) .stDownloadButton button {
  background:var(--surface); border:1px solid var(--border-strong); color:var(--text); }
:is(.stApp, .stDialog) button[data-testid="stBaseButton-secondary"] *, :is(.stApp, .stDialog) button[data-testid="stBaseButton-secondaryFormSubmit"] *,
.stApp [data-testid="stPopover"] button *, :is(.stApp, .stDialog) .stDownloadButton button * { color:var(--text) !important; }
:is(.stApp, .stDialog) button[data-testid="stBaseButton-secondary"]:hover, :is(.stApp, .stDialog) button[data-testid="stBaseButton-secondaryFormSubmit"]:hover,
.stApp [data-testid="stPopover"] button:hover, :is(.stApp, .stDialog) .stDownloadButton button:hover {
  border-color:var(--primary); background:var(--primary-soft); }
:is(.stApp, .stDialog) button[data-testid="stBaseButton-secondary"]:hover *, .stApp [data-testid="stPopover"] button:hover *,
:is(.stApp, .stDialog) .stDownloadButton button:hover * { color:var(--primary-ink) !important; }
:is(.stApp, .stDialog) button[data-testid="stBaseButton-tertiary"] { color:var(--text-2); }
:is(.stApp, .stDialog) button[data-testid="stBaseButton-tertiary"]:hover { color:var(--primary); background:var(--primary-soft); }
.stApp button:disabled, :is(.stApp, .stDialog) button[disabled] { opacity:.45 !important; cursor:not-allowed !important;
  transform:none !important; box-shadow:none !important; }
/* The theme switch: a quiet round-cornered icon button wherever it appears. */
[class*="st-key-theme_toggle"] button { min-height:2.4rem; padding:0 .8rem; border-radius:999px !important; }

/* ---------- Inputs ----------
   Streamlit 1.67 draws fields with react-aria: text fields are *RootElement boxes and
   selects/dates are role="group" boxes. Older baseweb hooks are kept for safety. */
.stApp [data-testid="stTextInputRootElement"], .stApp [data-testid="stTextAreaRootElement"],
.stApp [data-testid="stNumberInputContainer"], .stApp [data-rac][role="group"],
.stApp [data-baseweb="input"], .stApp [data-baseweb="textarea"], .stApp [data-baseweb="select"] > div,
.stApp [data-baseweb="base-input"] {
  background:var(--input-bg) !important; border-color:var(--border-strong) !important; border-radius:var(--radius-sm) !important;
  transition:border-color .15s ease, box-shadow .15s ease; }
.stApp input, .stApp textarea, .stApp [data-rac][role="group"] *, .stApp [data-baseweb="select"] * {
  color:var(--text) !important; -webkit-text-fill-color:var(--text) !important; background-color:transparent !important;
  caret-color:var(--primary); }
.stApp input::placeholder, .stApp textarea::placeholder { color:var(--muted) !important; -webkit-text-fill-color:var(--muted) !important; opacity:1; }
.stApp [data-testid="stTextInputRootElement"]:focus-within, .stApp [data-testid="stTextAreaRootElement"]:focus-within,
.stApp [data-testid="stNumberInputContainer"]:focus-within, .stApp [data-rac][role="group"]:focus-within,
.stApp [data-baseweb="input"]:focus-within, .stApp [data-baseweb="select"] > div:focus-within {
  border-color:var(--primary) !important; box-shadow:0 0 0 3px color-mix(in srgb, var(--primary) 22%, transparent) !important; }
.stApp [data-testid="stNumberInputStepDown"], .stApp [data-testid="stNumberInputStepUp"] { background:var(--surface-2) !important; }
.stApp [data-testid="stNumberInputStepDown"] *, .stApp [data-testid="stNumberInputStepUp"] * { color:var(--text) !important; fill:var(--text); }
.stApp [data-rac][role="group"] svg, .stApp [data-testid="stTextInputRootElement"] svg,
.stApp [data-baseweb="select"] svg { fill:var(--muted) !important; color:var(--muted) !important; }
/* The small "?" help icon only. A real button given help text is also wrapped in stTooltipIcon in
   Streamlit 1.67, so st.button / form buttons (data-testid stBaseButton-*) are excluded here. */
.stApp [data-testid="stTooltipIcon"] button:not([data-testid^="stBaseButton"]),
.stApp [data-testid="stTooltipIcon"] button:not([data-testid^="stBaseButton"]) svg {
  color:var(--text-2) !important; opacity:.75; stroke:currentColor; background:transparent !important; }
.stApp [data-testid="stTooltipIcon"] button:not([data-testid^="stBaseButton"]):hover svg { color:var(--primary) !important; }
/* The sidebar stays navy in both themes, so its fields stay dark too. */
.stApp [data-testid="stSidebar"] [data-rac][role="group"], .stApp [data-testid="stSidebar"] [data-testid="stTextInputRootElement"] {
  background:rgba(148,163,184,.1) !important; border-color:rgba(148,163,184,.3) !important; }
.stApp [data-testid="stSidebar"] [data-rac][role="group"] *, .stApp [data-testid="stSidebar"] input {
  color:#F1F5F9 !important; -webkit-text-fill-color:#F1F5F9 !important; }
.stApp [data-testid="stSidebar"] [data-testid="stTooltipIcon"] svg { color:#94A3B8 !important; }
/* react-aria pop-up lists live outside .stApp */
[role="listbox"] { background:var(--surface) !important; border:1px solid var(--border) !important;
  border-radius:var(--radius-sm) !important; box-shadow:var(--shadow-hover) !important; }
[role="listbox"] [role="option"], [role="listbox"] [role="option"] * { color:var(--text) !important; }
[role="listbox"] [role="option"][data-focused], [role="listbox"] [role="option"]:hover,
[role="listbox"] [role="option"][aria-selected="true"] { background:var(--primary-soft) !important; }
[role="dialog"][data-rac], [role="grid"][data-rac] { background:var(--surface) !important; color:var(--text) !important; }
[role="grid"][data-rac] * { color:var(--text); }
[role="grid"][data-rac] [aria-selected="true"] * , [role="grid"][data-rac] [data-selected] { background:var(--primary) !important; color:var(--on-primary) !important; }
.stApp [data-testid="stWidgetLabel"] p, .stApp label p { font-weight:500; }
.stApp [data-baseweb="radio"] div:first-child, .stApp [data-baseweb="checkbox"] span:first-child { border-color:var(--border-strong); }
.stApp [data-baseweb="tag"] { background:var(--primary-soft) !important; }
.stApp [data-baseweb="tag"] * { color:var(--primary-ink) !important; }
[data-testid="stFileUploaderDropzone"] { background:var(--surface-2) !important; border:1.5px dashed var(--border-strong) !important;
  border-radius:var(--radius) !important; }
[data-testid="stFileUploaderDropzone"] * { color:var(--text-2) !important; }
[data-testid="stFileUploaderFile"] * { color:var(--text) !important; }
/* Menus and pop-ups open outside .stApp, so they are styled from the document root. */
[data-baseweb="popover"] [data-baseweb="menu"], [data-baseweb="popover"] ul[role="listbox"],
[data-baseweb="popover"] > div > div { background:var(--surface) !important; border-color:var(--border) !important; }
[data-baseweb="popover"] li, [data-baseweb="popover"] li * { color:var(--text) !important; }
[data-baseweb="popover"] li:hover, [data-baseweb="popover"] li[aria-selected="true"] { background:var(--primary-soft) !important; }
[data-baseweb="calendar"], [data-baseweb="calendar"] * { background-color:var(--surface) !important; color:var(--text) !important; }
[data-baseweb="calendar"] [aria-selected="true"] div, [data-baseweb="calendar"] [aria-selected="true"] {
  background-color:var(--primary) !important; color:var(--on-primary) !important; }
[data-testid="stPopoverBody"], div[data-testid="stPopoverBody"] { background:var(--surface) !important; color:var(--text); }
[data-baseweb="tooltip"] div { background:#0B1B33 !important; color:#F1F5F9 !important; }

/* ---------- Surfaces: cards, metrics, expanders, tabs, alerts, tables ---------- */
.stApp div[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]),
.stApp [data-testid="stVerticalBlockBorderWrapper"][class*="st-key-"],
.stApp div[data-testid="stForm"] {
  border-color:var(--border) !important; border-radius:var(--radius) !important; }
.stApp [data-testid="stVerticalBlockBorderWrapper"] { transition:box-shadow .2s ease, transform .2s ease, border-color .2s ease; }
.stApp [data-testid="stForm"] { background:var(--surface); box-shadow:var(--shadow); }
.stApp [data-testid="stMetric"] { background:var(--surface); border:1px solid var(--border) !important; border-radius:var(--radius);
  padding:1rem 1.1rem !important; box-shadow:var(--shadow); position:relative; overflow:hidden; }
.stApp [data-testid="stMetric"]::before { content:""; position:absolute; inset:0 auto 0 0; width:4px;
  background:linear-gradient(180deg, var(--primary), var(--accent)); }
.stApp [data-testid="stMetricValue"], .stApp [data-testid="stMetricValue"] * { color:var(--heading) !important;
  font-family:var(--font-heading) !important; font-weight:700; font-size:clamp(1.2rem, 1.9vw, 1.75rem); white-space:normal !important;
  overflow-wrap:normal !important; word-break:normal !important; hyphens:none;
  overflow:visible !important; text-overflow:clip !important; line-height:1.15; }
.stApp [data-testid="stMetricLabel"], .stApp [data-testid="stMetricLabel"] * { color:var(--muted) !important; font-weight:500; }
.stApp [data-testid="stExpander"] details { background:var(--surface); border:1px solid var(--border) !important;
  border-radius:var(--radius) !important; }
.stApp [data-testid="stExpander"] summary:hover * { color:var(--primary) !important; }
.stApp [data-testid="stExpander"] summary svg { fill:var(--muted); color:var(--muted); }
.stApp [data-testid="stTabs"] [role="tablist"] { gap:.25rem; border-bottom:1px solid var(--border); }
.stApp [data-testid="stTabs"] [role="tab"] { padding:.55rem .9rem; border-radius:10px 10px 0 0; }
.stApp [data-testid="stTabs"] [role="tab"] p { color:var(--muted); font-weight:600; }
.stApp [data-testid="stTabs"] [role="tab"]:hover p { color:var(--text); }
.stApp [data-testid="stTabs"] [role="tab"][aria-selected="true"] p { color:var(--primary); }
.stApp [data-baseweb="tab-highlight"] { background:var(--primary) !important; height:3px; border-radius:3px; }
.stApp [data-baseweb="tab-border"] { background:transparent !important; }
.stApp [data-testid="stAlert"] > div { border-radius:var(--radius) !important; border:1px solid transparent; }
.stApp [data-testid="stAlertContentInfo"] { background:transparent !important; border:0 !important; }
.stApp [data-testid="stAlert"] > div:has([data-testid="stAlertContentInfo"]) { background:var(--info-soft) !important; border-color:color-mix(in srgb, var(--info) 30%, transparent) !important; }
.stApp [data-testid="stAlertContentSuccess"] { background:transparent !important; border:0 !important; }
.stApp [data-testid="stAlert"] > div:has([data-testid="stAlertContentSuccess"]) { background:var(--success-soft) !important; border-color:color-mix(in srgb, var(--success) 30%, transparent) !important; }
.stApp [data-testid="stAlertContentWarning"] { background:transparent !important; border:0 !important; }
.stApp [data-testid="stAlert"] > div:has([data-testid="stAlertContentWarning"]) { background:var(--warning-soft) !important; border-color:color-mix(in srgb, var(--warning) 30%, transparent) !important; }
.stApp [data-testid="stAlertContentError"] { background:transparent !important; border:0 !important; }
.stApp [data-testid="stAlert"] > div:has([data-testid="stAlertContentError"]) { background:var(--danger-soft) !important; border-color:color-mix(in srgb, var(--danger) 30%, transparent) !important; }
.stApp [data-testid="stAlert"] *, .stApp [data-testid="stAlert"] p { color:var(--text) !important; }
.stApp [data-testid="stAlertContentInfo"] svg, .stApp [data-testid="stAlertContentInfo"] [data-testid="stIconMaterial"] { color:var(--info) !important; fill:var(--info); }
.stApp [data-testid="stAlertContentSuccess"] [data-testid="stIconMaterial"] { color:var(--success) !important; }
.stApp [data-testid="stAlertContentWarning"] [data-testid="stIconMaterial"] { color:var(--warning) !important; }
.stApp [data-testid="stAlertContentError"] [data-testid="stIconMaterial"] { color:var(--danger) !important; }
.stApp [data-testid="stDataFrame"] { border-radius:var(--radius); overflow:hidden; border:1px solid var(--border);
  filter:$grid_filter; }
.stApp [data-testid="stTable"] table { background:var(--surface); color:var(--text); border-color:var(--border); }
.stApp [data-testid="stTable"] th { background:var(--surface-2); color:var(--muted); }
.stApp [data-testid="stTable"] td { border-color:var(--border); }
.stApp [data-testid="stVegaLiteChart"], .stApp [data-testid="stArrowVegaLiteChart"] { background:transparent; }
.stApp [data-testid="stSpinner"] * { color:var(--text-2) !important; }
[data-testid="stToast"] { background:var(--surface) !important; border:1px solid var(--border); box-shadow:var(--shadow-hover); }
[data-testid="stToast"] * { color:var(--text) !important; }
.stDialog [role="dialog"] > div:first-child button svg, .stDialog [role="dialog"] button[aria-label="Close"] svg { color:var(--text-2) !important; fill:currentColor; }
[role="dialog"] { background:var(--surface) !important; border:1px solid var(--border); border-radius:var(--radius-lg) !important; }
[role="dialog"] *:not(button):not(button *) { color:var(--text); }
[role="dialog"] h1, [role="dialog"] h2, [role="dialog"] h3, [role="dialog"] [data-testid="stDialogHeader"] * { color:var(--heading) !important; }
[data-testid="stSegmentedControl"] button, [data-testid="stButtonGroup"] button { background:var(--surface) !important;
  border-color:var(--border-strong) !important; }
[data-testid="stSegmentedControl"] button *, [data-testid="stButtonGroup"] button * { color:var(--text-2) !important; }
[data-testid="stSegmentedControl"] button[kind*="Active"], [data-testid="stButtonGroup"] button[kind*="Active"],
[data-testid="stSegmentedControl"] button[aria-checked="true"], [data-testid="stButtonGroup"] button[aria-checked="true"] {
  background:var(--primary-soft) !important; border-color:var(--primary) !important; }
[data-testid="stSegmentedControl"] button[kind*="Active"] *, [data-testid="stButtonGroup"] button[kind*="Active"] *,
[data-testid="stButtonGroup"] button[aria-checked="true"] * { color:var(--primary-ink) !important; }
.stApp [data-testid="stProgress"] > div > div { background:var(--surface-3); }
.stApp [data-testid="stProgress"] > div > div > div > div { background:var(--primary); }

/* ---------- Chat ---------- */
.stApp [data-testid="stChatMessage"] { background:transparent; padding:.35rem 0; gap:.75rem; }
.stApp [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) { flex-direction:row-reverse; text-align:right; }
.stApp [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) [data-testid="stText"],
.stApp [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) .stText {
  display:inline-block; text-align:left; background:var(--primary); color:var(--on-primary) !important;
  padding:.6rem .9rem; border-radius:16px 16px 4px 16px; max-width:85%; font-family:var(--font-body); }
.stApp [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) [data-testid="stText"] * { color:var(--on-primary) !important; }
.stApp [data-testid="stChatMessageAvatarUser"] { background:var(--primary-soft) !important; }
.stApp [data-testid="stChatMessageAvatarUser"] * { color:var(--primary-ink) !important; }
.stApp [data-testid="stChatMessageAvatarAssistant"] { background:var(--ai-soft) !important; }
.stApp [data-testid="stChatMessageAvatarAssistant"] * { color:var(--ai) !important; }
.stApp [data-testid="stChatMessage"] .panel-ai { margin:0; border-radius:4px 16px 16px 16px; }

/* ---------- Components from ui_components ---------- */
.badge { display:inline-flex; align-items:center; gap:.3rem; padding:.16rem .62rem; border-radius:999px;
  font-size:.75rem; font-weight:600; border:1px solid transparent; white-space:nowrap; line-height:1.4; vertical-align:middle; }
.badge-forest { background:var(--primary-soft); color:var(--primary-ink); border-color:color-mix(in srgb, var(--primary) 25%, transparent); }
.badge-terracotta { background:var(--danger-soft); color:var(--danger); border-color:color-mix(in srgb, var(--danger) 25%, transparent); }
.badge-gold { background:var(--warning-soft); color:var(--warning); border-color:color-mix(in srgb, var(--warning) 25%, transparent); }
.badge-stone { background:var(--neutral-soft); color:var(--neutral-ink); border-color:var(--border); }
.badge-ai { background:var(--ai-soft); color:var(--ai); border-color:color-mix(in srgb, var(--ai) 30%, transparent); }
.badge-info { background:var(--info-soft); color:var(--info); border-color:color-mix(in srgb, var(--info) 25%, transparent); }

.panel { border-radius:var(--radius); padding:.95rem 1.1rem; margin:.55rem 0; background:var(--surface);
  border:1px solid var(--border); box-shadow:var(--shadow); color:var(--text); }
.panel * { color:inherit; }
.panel-head { display:flex; align-items:center; flex-wrap:wrap; gap:.5rem; font-weight:700; font-size:.74rem;
  text-transform:uppercase; letter-spacing:.08em; margin-bottom:.45rem; }
.panel-foot { margin-top:.65rem; font-size:.75rem; color:var(--muted) !important; }
.panel-rule { border-left:4px solid var(--primary); }
.panel-rule .panel-head { color:var(--primary) !important; }
.panel-ai { background:var(--ai-soft); border:1px dashed color-mix(in srgb, var(--ai) 55%, transparent); box-shadow:none; }
.panel-ai .panel-head { color:var(--ai) !important; }
.panel-ai .badge-ai { background:var(--surface); }
.panel-human { background:linear-gradient(135deg, #0B2540, #0F4C5C); border:1px solid rgba(94,234,212,.25); }
.panel-human, .panel-human * { color:#E6F4F1 !important; }
.panel-human .panel-head { color:#5EEAD4 !important; }
.meter { height:6px; background:var(--surface-3); border-radius:4px; overflow:hidden; margin-top:.3rem; }
.meter > span { display:block; height:100%; background:var(--ai); }

.stat { display:flex; gap:.85rem; align-items:flex-start; background:var(--surface); border:1px solid var(--border);
  border-radius:var(--radius); padding:1rem 1.05rem; height:100%; min-height:5.8rem; box-shadow:var(--shadow);
  transition:box-shadow .2s ease, transform .2s ease; }
.stat:hover { box-shadow:var(--shadow-hover); transform:translateY(-2px); }
.stat-ico { flex:none; width:2.5rem; height:2.5rem; border-radius:12px; display:inline-flex; align-items:center;
  justify-content:center; font-family:'Material Symbols Rounded'; font-size:1.35rem; line-height:1;
  background:var(--primary-soft); color:var(--primary-ink); }
.stat-ico.terracotta { background:var(--danger-soft); color:var(--danger); }
.stat-ico.gold { background:var(--warning-soft); color:var(--warning); }
.stat-ico.stone { background:var(--neutral-soft); color:var(--neutral-ink); }
.stat-ico.ai { background:var(--ai-soft); color:var(--ai); }
.stat-ico.info { background:var(--info-soft); color:var(--info); }
.stat-body { min-width:0; }
.stat-value { font-family:var(--font-heading); font-size:1.75rem; font-weight:700; color:var(--heading); line-height:1.1; }
.stat-value.long { font-size:1.08rem; line-height:1.35; overflow-wrap:break-word; padding:.2rem 0; }
.stat-label { color:var(--muted); font-size:.8rem; font-weight:500; margin-top:.15rem; }

/* Case queue cards (case worker) */
.cq { display:flex; gap:.9rem; align-items:center; }
.cq-ico { flex:none; width:2.6rem; height:2.6rem; border-radius:12px; display:inline-flex; align-items:center; justify-content:center;
  font-family:'Material Symbols Rounded'; font-size:1.35rem; background:var(--neutral-soft); color:var(--neutral-ink); }
.cq-ico.p1 { background:var(--danger-soft); color:var(--danger); } .cq-ico.p2 { background:var(--warning-soft); color:var(--warning); }
.cq-ico.p3 { background:var(--primary-soft); color:var(--primary-ink); } .cq-ico.p4 { background:var(--info-soft); color:var(--info); }
.cq-body { min-width:0; }
.cq-title { font-family:var(--font-heading); font-weight:700; color:var(--heading); font-size:1rem; }
.cq-title span { font-family:var(--font-body); font-weight:500; color:var(--muted); font-size:.86rem; margin-left:.55rem; }
.cq-chips { display:flex; flex-wrap:wrap; gap:.35rem; margin-top:.35rem; }
.stApp [class*="st-key-casecard_"]:has(.cq-ico.p1) { border-left:4px solid var(--danger) !important; }
.stApp [class*="st-key-casecard_"]:has(.cq-ico.p2) { border-left:4px solid var(--warning) !important; }
.case-card { background:var(--surface); border:1px solid var(--border); border-radius:var(--radius); padding:.8rem 1rem;
  margin:.45rem 0; border-left:5px solid var(--muted); box-shadow:var(--shadow); }
.case-card.p1 { border-left-color:var(--danger); } .case-card.p2 { border-left-color:var(--warning); }
.case-card.p3 { border-left-color:var(--primary); }
.case-title { font-weight:650; color:var(--heading); }
.case-meta { color:var(--muted); font-size:.82rem; }
.timeline { border-left:2px solid var(--border); margin-left:.5rem; padding-left:1.1rem; }
.tl-item { position:relative; padding:.25rem 0 .85rem; }
.tl-item::before { content:""; position:absolute; left:-1.5rem; top:.5rem; width:.75rem; height:.75rem; border-radius:50%;
  background:var(--surface-3); border:2px solid var(--surface); box-shadow:0 0 0 1px var(--border-strong); }
.tl-item.current::before { background:var(--accent); box-shadow:0 0 0 4px var(--accent-soft); }
.tl-item.done::before { background:var(--primary); box-shadow:0 0 0 1px var(--primary); }
.tl-when { color:var(--muted); font-size:.78rem; }
.check { display:flex; gap:.65rem; padding:.55rem 0; border-bottom:1px solid var(--border); }
.check-box { width:1.1rem; height:1.1rem; border:2px solid var(--border-strong); border-radius:5px; flex:none; margin-top:.2rem; }
.check.done .check-box { background:var(--primary); border-color:var(--primary); }
.empty { text-align:center; padding:1.8rem 1rem; color:var(--muted); background:var(--surface-2);
  border:1px dashed var(--border-strong); border-radius:var(--radius); }
.empty .case-meta { margin-top:.25rem; }
.scheme-for { color:var(--muted); font-size:.9rem; }

/* Role cards (landing) */
[class*="st-key-role_card_"] { background:var(--surface); border-radius:var(--radius-lg) !important; box-shadow:var(--shadow);
  border:1px solid var(--border) !important; position:relative; overflow:hidden; }
[class*="st-key-role_card_"]::before { content:""; position:absolute; inset:0 0 auto 0; height:4px;
  background:linear-gradient(90deg, var(--primary), var(--accent)); }
[class*="st-key-role_card_"]:hover { transform:translateY(-3px); box-shadow:var(--shadow-hover); border-color:color-mix(in srgb, var(--primary) 35%, var(--border)) !important; }
[class*="st-key-role_card"] h2 [role="img"] { color:var(--primary-ink) !important; background:var(--primary-soft);
  border-radius:14px; padding:.55rem; font-size:1.6rem; }
.role-title { font-family:var(--font-heading); font-weight:700; color:var(--heading); font-size:1.2rem; margin:.2rem 0; }
.role-text { color:var(--muted); font-size:.92rem; min-height:5.2rem; line-height:1.55; }

/* Generic hover lift for keyed cards */
.stApp [class*="st-key-app_card_"], .stApp [class*="st-key-homeapp_card_"], .stApp [class*="st-key-casecard_"],
.stApp [class*="st-key-tile_"] {
  background:var(--surface); box-shadow:var(--shadow); transition:box-shadow .18s ease, transform .18s ease, border-color .18s ease; }
.stApp [class*="st-key-app_card_"]:hover, .stApp [class*="st-key-homeapp_card_"]:hover, .stApp [class*="st-key-casecard_"]:hover,
.stApp [class*="st-key-tile_"]:hover { box-shadow:var(--shadow-hover); transform:translateY(-1px);
  border-color:color-mix(in srgb, var(--primary) 30%, var(--border)) !important; }

/* ---------- Workspace header (compact page title for dashboards) ---------- */
.stApp [class*="st-key-wsh_"] { position:relative; overflow:hidden; border-radius:var(--radius-lg);
  padding:1.15rem 1.4rem 1.1rem; margin-bottom:.35rem; border:1px solid var(--glass-border);
  background:radial-gradient(520px 200px at 100% 0%, color-mix(in srgb, var(--primary) 16%, transparent), transparent 70%),
    radial-gradient(420px 180px at 0% 120%, color-mix(in srgb, var(--accent) 10%, transparent), transparent 70%), var(--glass);
  backdrop-filter:blur(14px) saturate(140%); -webkit-backdrop-filter:blur(14px) saturate(140%);
  box-shadow:var(--shadow), inset 0 1px 0 var(--glass-hi); }
.stApp [class*="st-key-wsh_"] h1 { font-size:1.75rem !important; margin:.05rem 0 .1rem !important; padding:0 !important; }
.wsh-eyebrow { font-size:.72rem; font-weight:700; letter-spacing:.12em; text-transform:uppercase; color:var(--primary); }
.wsh-sub { color:var(--muted); font-size:.93rem; line-height:1.5; max-width:46rem; }
.wsh-chips { display:flex; flex-wrap:wrap; gap:.45rem; margin-top:.65rem; }
.wsh-chip { display:inline-flex; align-items:center; gap:.35rem; font-size:.76rem; font-weight:600; color:var(--text-2);
  background:var(--surface); border:1px solid var(--border); border-radius:999px; padding:.22rem .65rem; }
.wsh-chip .i { font-family:'Material Symbols Rounded'; font-size:.98rem; color:var(--primary); }
.stApp [class*="st-key-wsh_"] .stButton button { min-height:2.55rem; }
.stApp [class*="st-key-wsh_"] [data-testid="stColumn"]:last-child [data-testid="stVerticalBlock"] { gap:.5rem; }

/* ---------- KPI tiles: real st.metric with an icon, a note and a sparkline ---------- */
.stApp [class*="st-key-kpi_"] { --kt:var(--primary); --kt-soft:var(--primary-soft); }
.stApp [class*="st-key-kpi_terracotta"] { --kt:var(--danger); --kt-soft:var(--danger-soft); }
.stApp [class*="st-key-kpi_gold"] { --kt:var(--warning); --kt-soft:var(--warning-soft); }
.stApp [class*="st-key-kpi_info"] { --kt:var(--info); --kt-soft:var(--info-soft); }
.stApp [class*="st-key-kpi_stone"] { --kt:var(--neutral-ink); --kt-soft:var(--neutral-soft); }
.stApp [class*="st-key-kpi_ai"] { --kt:var(--ai); --kt-soft:var(--ai-soft); }
.stApp [class*="st-key-kpi_"] [data-testid="stMetric"] { padding:1rem 1.1rem .85rem !important; min-height:7.4rem;
  transition:box-shadow .2s ease, transform .2s ease; }
.stApp [class*="st-key-kpi_"] [data-testid="stMetric"]:hover { box-shadow:var(--shadow-hover); transform:translateY(-2px); }
.stApp [class*="st-key-kpi_"] [data-testid="stMetric"]::before { width:auto; inset:0 0 auto 0; height:3px;
  background:linear-gradient(90deg, var(--kt), color-mix(in srgb, var(--kt) 25%, transparent)); }
.stApp [class*="st-key-kpi_"] [data-testid="stMetricIcon"] { color:var(--kt) !important; position:absolute; top:.95rem; right:1rem;
  background:var(--kt-soft); border-radius:12px; width:2.35rem; height:2.35rem; display:inline-flex !important;
  align-items:center; justify-content:center; font-size:1.3rem !important; }
.stApp [class*="st-key-kpi_"] [data-testid="stMetricLabel"] { padding-right:2.8rem; }
.stApp [class*="st-key-kpi_"] [data-testid="stMetricLabel"] > div { gap:0 !important; }
.stApp [class*="st-key-kpi_"] [data-testid="stMetricLabel"] > div > span:first-child { width:0; overflow:visible; }
.stApp [class*="st-key-kpi_"] [data-testid="stMetricLabel"] p { font-size:.83rem; }
.stApp [class*="st-key-kpi_"] [data-testid="stMetricValue"], .stApp [class*="st-key-kpi_"] [data-testid="stMetricValue"] * {
  font-size:1.95rem !important; letter-spacing:-.02em; }
.stApp [class*="st-key-kpi_"] [data-testid="stMetricDelta"] { background:var(--kt-soft) !important; border-radius:999px;
  padding:.08rem .55rem !important; width:fit-content; }
.stApp [class*="st-key-kpi_"] [data-testid="stMetricDelta"], .stApp [class*="st-key-kpi_"] [data-testid="stMetricDelta"] * {
  color:var(--kt) !important; font-size:.74rem !important; font-weight:600; }
.stApp [class*="st-key-kpi_"] [data-testid="stMetric"] svg path { stroke:var(--kt); }

/* ---------- Panels, charts and lists used on the dashboards ---------- */
.panel-t { display:flex; align-items:center; justify-content:space-between; gap:.6rem; margin:-.1rem 0 .55rem; }
.panel-t .t { display:flex; align-items:center; gap:.5rem; font-family:var(--font-heading); font-weight:700;
  font-size:1.02rem; color:var(--heading); }
.panel-t .i { font-family:'Material Symbols Rounded'; font-size:1.15rem; color:var(--primary); width:1.95rem; height:1.95rem;
  border-radius:10px; background:var(--primary-soft); display:inline-flex; align-items:center; justify-content:center; }
.panel-t .s { color:var(--muted); font-size:.76rem; white-space:nowrap; text-align:right; }
.panel-t .t { min-width:0; }
.donut-wrap { display:flex; align-items:center; gap:1.3rem; flex-wrap:wrap; padding:.2rem 0 .3rem; }
.donut { width:9.2rem; height:9.2rem; border-radius:50%; position:relative; flex:none; }
.donut-hole { position:absolute; inset:16%; border-radius:50%; background:var(--surface); display:flex; flex-direction:column;
  align-items:center; justify-content:center; box-shadow:inset 0 0 0 1px var(--border); text-align:center; }
.donut-hole b { font-family:var(--font-heading); font-size:1.6rem; color:var(--heading); line-height:1; }
.donut-hole span { color:var(--muted); font-size:.68rem; margin-top:.2rem; max-width:5.4rem; line-height:1.25; }
.donut-legend { list-style:none; margin:0; padding:0; flex:1 1 9rem; min-width:9rem; }
.donut-legend li { display:grid; grid-template-columns:.7rem 1fr auto 2.6rem; align-items:center; gap:.5rem; padding:.3rem 0;
  font-size:.84rem; color:var(--text-2); }
.donut-legend .sw { width:.7rem; height:.7rem; border-radius:4px; }
.donut-legend b { color:var(--heading); font-weight:700; text-align:right; }
.donut-legend .pc { color:var(--muted); font-size:.76rem; text-align:right; }
.barlist { display:flex; flex-direction:column; gap:.7rem; padding:.15rem 0 .25rem; }
.bl-top { display:flex; justify-content:space-between; gap:.6rem; font-size:.84rem; margin-bottom:.3rem; }
.bl-label { color:var(--text-2); overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.bl-val { color:var(--heading); font-weight:700; }
.bl-bar { height:.5rem; border-radius:999px; background:var(--surface-2); overflow:hidden; }
.bl-bar span { display:block; height:100%; border-radius:999px; }
.feed { display:flex; flex-direction:column; }
.feed-row { display:flex; gap:.7rem; padding:.55rem 0; border-bottom:1px dashed var(--border); }
.feed-row:last-child { border-bottom:0; }
.feed-ico { font-family:'Material Symbols Rounded'; font-size:1.1rem; width:2rem; height:2rem; flex:none; border-radius:10px;
  display:inline-flex; align-items:center; justify-content:center; background:var(--surface-2); }
.feed-t { font-size:.86rem; color:var(--text); font-weight:600; line-height:1.35; }
.feed-m { font-size:.75rem; color:var(--muted); margin-top:.1rem; }
.q-row { display:flex; align-items:center; gap:.85rem; min-width:0; }
.q-mark { width:.3rem; align-self:stretch; min-height:2.6rem; border-radius:4px; background:var(--border-strong); flex:none; }
.q-mark.p1 { background:var(--danger); } .q-mark.p2 { background:var(--warning); }
.q-mark.p3 { background:var(--primary); } .q-mark.p4 { background:var(--info); }
.q-main { flex:1 1 auto; min-width:0; }
.q-title { font-family:var(--font-heading); font-weight:700; color:var(--heading); font-size:.95rem; white-space:nowrap;
  overflow:hidden; text-overflow:ellipsis; }
.q-title span { font-family:var(--font-body); font-weight:500; color:var(--text-2); font-size:.84rem; margin-left:.55rem; }
.q-chips { display:flex; flex-wrap:wrap; gap:.35rem; margin-top:.3rem; align-items:center; }
.q-stage, .q-extra { display:inline-flex; align-items:center; gap:.25rem; font-size:.74rem; color:var(--muted); }
.q-stage .i { font-family:'Material Symbols Rounded'; font-size:.95rem; }
.q-when { color:var(--muted); font-size:.75rem; white-space:nowrap; }
.stApp [class*="st-key-qrow_"] { padding:.15rem .1rem; border-bottom:1px solid var(--border); }
.stApp [class*="st-key-qrow_"]:last-of-type { border-bottom:0; }
.stApp [class*="st-key-qrow_"] .stButton button { min-height:2.1rem; padding:0 .8rem; font-size:.84rem; }
.sp-head { font-size:.78rem; color:var(--muted); margin-bottom:.35rem; }
.spark { display:flex; align-items:flex-end; gap:.35rem; height:4.2rem; padding-bottom:1rem; margin-bottom:.4rem;
  border-bottom:1px dashed var(--border); }
.sp-col { flex:1 1 0; height:100%; display:flex; flex-direction:column; justify-content:flex-end; position:relative; }
.sp-col span { display:block; border-radius:5px 5px 2px 2px; background:linear-gradient(180deg, var(--accent), var(--primary)); opacity:.85; }
.sp-col em { position:absolute; bottom:-1rem; left:0; right:0; text-align:center; font-style:normal; font-size:.62rem; color:var(--muted); }
.journey { display:flex; gap:0; margin:.55rem 0 .2rem; }
.jr-step { flex:1 1 0; position:relative; display:flex; flex-direction:column; align-items:center; gap:.35rem; min-width:0; }
.jr-step::before { content:""; position:absolute; top:.45rem; left:-50%; width:100%; height:3px; background:var(--surface-3); z-index:0; }
.jr-step:first-child::before { display:none; }
.jr-step.done::before, .jr-step.now::before { background:var(--primary); }
.jr-dot { width:.95rem; height:.95rem; border-radius:50%; background:var(--surface); border:3px solid var(--surface-3); z-index:1; }
.jr-step.done .jr-dot { background:var(--primary); border-color:var(--primary); }
.jr-step.now .jr-dot { border-color:var(--primary); box-shadow:0 0 0 5px var(--primary-soft); }
.jr-name { font-size:.7rem; color:var(--muted); text-align:center; line-height:1.2; padding:0 .15rem; overflow-wrap:anywhere; }
.jr-step.now .jr-name { color:var(--primary-ink); font-weight:700; }
.jr-step.done .jr-name { color:var(--text-2); }

/* Section heading with an icon */
.sec-head { display:flex; align-items:center; justify-content:space-between; gap:.6rem; margin:1.4rem 0 .6rem; }
.sec-head .t { display:flex; align-items:center; gap:.55rem; font-family:var(--font-heading); font-weight:700;
  font-size:1.08rem; color:var(--heading); }
.sec-head .i { font-family:'Material Symbols Rounded'; font-size:1.2rem; color:var(--primary); }
.sec-head .s { color:var(--muted); font-size:.82rem; }

@media (max-width: 768px) {
  .block-container { padding:1rem .9rem 2.5rem; }
  h1 { font-size:1.55rem !important; }
  .role-text { min-height:0; }
  .stApp [class*="st-key-banner_"] { padding:1.2rem 1.1rem; }
  [data-testid="stHorizontalBlock"] { gap:.6rem; }
}
</style>
""")


def css(theme: str = "light") -> str:
    """The global stylesheet for one theme ("light" or "dark")."""
    palette = PALETTES.get(theme, LIGHT)
    return _CSS.substitute(palette, navy=NAVY, navy_2=NAVY_2, teal=TEAL,
                           body_font=BODY_FONT, heading_font=HEADING_FONT)


CSS = css("light")  # kept for code that imported the stylesheet directly


def chart_colors(theme: str = "light") -> dict:
    """Colours for charts drawn in Python (Vega-Lite), matching the active theme."""
    p = PALETTES.get(theme, LIGHT)
    return {"bar": p["primary"], "bar_2": p["accent"], "text": p["text_2"], "muted": p["muted"],
            "grid": p["border"], "danger": p["danger"], "warning": p["warning"], "neutral": p["muted"],
            "series": [p["primary"], p["accent"], p["warning"], p["ai"], p["danger"], p["muted"]]}
