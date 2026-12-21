"""Reusable visual components. Each returns an HTML string or draws with Streamlit.

Three sources of information look different on purpose:
  rule_panel  - Python checks (forest rule, "Rule check")
  ai_panel    - output of a real AI call (violet, dashed, with call details)
  human_panel - a decision made by a named person (solid forest)
Never use ai_panel for Python logic. All dynamic text is HTML-escaped.
"""

from contextlib import contextmanager
from contextvars import ContextVar
from html import escape

import streamlit as st

from src.display_names import clean

TONES = {"forest", "terracotta", "gold", "stone", "ai"}

# Priority and status -> (label, tone). Labels carry the meaning, colour only supports it.
PRIORITY_TONE = {"P1": "terracotta", "P2": "gold", "P3": "forest", "P4": "stone"}
STATUS_TONE = {
    "OPEN": "gold", "AWAITING_VERIFICATION": "gold", "RESOLVED": "forest", "WAIVED": "stone",
    "PENDING": "gold", "APPROVED": "forest", "REJECTED": "terracotta", "SUBMITTED": "forest",
    "ACTIVE": "forest", "WITHDRAWN_BY_APPLICANT": "stone", "CLOSED": "stone",
    "OVERDUE": "terracotta", "DRAFT": "stone", "RETURNED": "gold",
}
REVIEW_LABEL = {"UNREVIEWED": "Not yet reviewed", "ACCEPTED": "Accepted by a person",
                "EDITED": "Edited by a person", "DISMISSED": "Dismissed by a person"}


def e(value: object) -> str:
    """HTML-escape a value for display (sample names read as they should on screen, see display_names)."""
    return escape(clean(value), quote=True)


def badge(text: str, tone: str = "stone") -> str:
    tone = tone if tone in TONES else "stone"
    return f'<span class="badge badge-{tone}">{e(text)}</span>'


def priority_badge_html(priority: str | None) -> str:
    return badge(priority, PRIORITY_TONE.get(priority, "stone")) if priority else badge("No priority")


def status_badge_html(status: str | None) -> str:
    if not status:
        return badge("Unknown")
    return badge(status.replace("_", " ").title(), STATUS_TONE.get(status, "stone"))


def hero(eyebrow: str, title: str, text: str, facts: list[str] | None = None) -> None:
    chips = "".join(f'<span class="hero-fact">{e(f)}</span>' for f in facts or [])
    st.markdown(f'<section class="hero"><div class="eyebrow">{e(eyebrow)}</div><h1>{e(title)}</h1>'
                f'<p>{e(text)}</p><div class="hero-facts">{chips}</div></section>',
                unsafe_allow_html=True)


def role_card_body(symbol: str, title: str, text: str) -> None:
    """Inside a st.container(key="role_card_<ROLE>"). The caller adds the entry button."""
    st.markdown(f"## :material/{symbol}:")
    st.markdown(f'<div class="role-title">{e(title)}</div><div class="role-text">{e(text)}</div>',
                unsafe_allow_html=True)


# Pages shown as a tab inside another page keep their caption but not their own big title.
_PAGE_TITLES = ContextVar("page_titles", default=True)


@contextmanager
def without_page_header():
    """Render a page's body as part of another page: its title and eyebrow are left out."""
    token = _PAGE_TITLES.set(False)
    try:
        yield
    finally:
        _PAGE_TITLES.reset(token)


def page_titles_on() -> bool:
    return _PAGE_TITLES.get()


def page_header(title: str, caption: str | None = None, eyebrow: str | None = None) -> None:
    if not _PAGE_TITLES.get():
        if caption:
            st.caption(caption)
        return
    if eyebrow:
        st.markdown(f'<div class="section-label">{e(eyebrow)}</div>', unsafe_allow_html=True)
    st.title(title)
    if caption:
        st.caption(caption)


# Icons and tones for stat cards, chosen from the label so every existing caller gets them.
STAT_STYLE = [
    ("correction", "build", "terracotta"), ("overdue", "schedule", "terracotta"), ("escalat", "priority_high", "terracotta"),
    ("problem", "error", "terracotta"), ("waiting", "hourglass_top", "gold"), ("pending", "pending_actions", "gold"),
    ("review", "rule", "gold"), ("unassigned", "inbox", "gold"), ("open issue", "report", "gold"),
    ("draft", "edit_note", "stone"), ("resolved", "task_alt", "forest"), ("completed", "task_alt", "forest"),
    ("in progress", "autorenew", "info"), ("assigned", "assignment_ind", "forest"), ("total", "folder_open", "forest"),
    ("all applications", "folder_open", "forest"), ("application", "description", "forest"), ("stage", "timeline", "info"),
    ("submitted", "event_available", "info"), ("ai", "auto_awesome", "ai"), ("provider", "hub", "ai"),
    ("model", "memory", "ai"), ("document", "description", "info"), ("case worker", "groups", "info"),
    ("action", "task", "forest"), ("decision", "gavel", "forest"),
]


def stat_style(label: str) -> tuple[str, str]:
    low = label.lower()
    return next(((icon, tone) for word, icon, tone in STAT_STYLE if word in low), ("insights", "forest"))


def stat_card_html(label: str, value: object, icon: str | None = None, tone: str | None = None) -> str:
    shown = f"{value:,}" if isinstance(value, int) else e(value)
    long = " long" if len(str(shown)) > 11 else ""
    if long:  # let identifiers such as DOC_VERIFICATION wrap after an underscore, not mid-word
        shown = shown.replace("_", "_<wbr>")
    auto_icon, auto_tone = stat_style(label)
    icon, tone = e(icon or auto_icon), tone if tone in TONES | {"info"} else auto_tone
    return (f'<div class="stat"><span class="stat-ico {tone}" aria-hidden="true">{icon}</span>'
            f'<div class="stat-body"><div class="stat-value{long}">{shown}</div>'
            f'<div class="stat-label">{e(label)}</div></div></div>')


def stat_cards(items: list[tuple]) -> None:
    """A row of stat cards. Each item is (label, value) or (label, value, icon, tone)."""
    for column, item in zip(st.columns(len(items)), items):
        column.markdown(stat_card_html(*item), unsafe_allow_html=True)


def banner(key: str, eyebrow: str | None = None):
    """A dashboard banner (navy and teal) around the page title. Use as a context manager."""
    box = st.container(key=f"banner_{key}")
    if eyebrow:
        box.markdown(f'<div class="section-label">{e(eyebrow)}</div>', unsafe_allow_html=True)
    return box


def priority_colors() -> dict:
    """Chart colours for P1-P4 in the active theme."""
    return {p: chart_tone(p) for p in ("P1", "P2", "P3", "P4")}


def section_head(title: str, icon: str | None = None, note: str | None = None) -> None:
    """A section title with an optional Material icon and a short note on the right."""
    ico = f'<span class="i" aria-hidden="true">{e(icon)}</span>' if icon else ""
    side = f'<span class="s">{e(note)}</span>' if note else ""
    st.markdown(f'<div class="sec-head"><span class="t">{ico}{e(title)}</span>{side}</div>', unsafe_allow_html=True)


def bar_chart(rows: list[dict], x: str, y: str, *, horizontal: bool = False, height: int = 240,
              color_by: str | None = None, colors: dict | None = None) -> None:
    """A bar chart drawn in the colours of the active theme (Vega-Lite through Altair)."""
    import altair as alt
    import pandas as pd
    from src.theme import chart_colors
    from src.ui import current_theme
    c = chart_colors(current_theme())
    frame = pd.DataFrame(rows)
    if frame.empty:
        empty_state("Nothing to chart yet.")
        return
    color = alt.value(c["bar"])
    if color_by:
        domain = list(colors) if colors else sorted(frame[color_by].unique())
        rng = [colors[k] for k in domain] if colors else c["series"][:len(domain)]
        color = alt.Color(f"{color_by}:N", scale=alt.Scale(domain=domain, range=rng), legend=None)
    cat = alt.X(f"{x}:N", sort=None, title=None) if not horizontal else alt.Y(f"{x}:N", sort="-x", title=None)
    val = alt.Y(f"{y}:Q", title=None) if not horizontal else alt.X(f"{y}:Q", title=None)
    chart = (alt.Chart(frame).mark_bar(cornerRadiusEnd=5)
             .encode(**({"x": cat, "y": val} if not horizontal else {"y": cat, "x": val}), color=color,
                     tooltip=[alt.Tooltip(f"{x}:N"), alt.Tooltip(f"{y}:Q")])
             .properties(height=height, background="transparent")
             .configure_view(stroke=None)
             .configure_axis(labelColor=c["text"], titleColor=c["muted"], gridColor=c["grid"], domainColor=c["grid"],
                             tickColor=c["grid"], labelFont="Inter", labelFontSize=12, labelLimit=220)
             .configure_axisX(labelAngle=0))
    st.altair_chart(chart, width="stretch", theme=None)


def chart_tone(name: str) -> str:
    """A theme colour for a chart category (priority or status)."""
    from src.theme import chart_colors
    from src.ui import current_theme
    c = chart_colors(current_theme())
    return {"P1": c["danger"], "P2": c["warning"], "P3": c["bar"], "P4": c["neutral"]}.get(name, c["bar"])


def case_card_html(title: str, meta: str, priority: str | None = None,
                   status: str | None = None) -> str:
    css = f" {priority.lower()}" if priority else ""
    badges = (priority_badge_html(priority) if priority else "") + " " + \
             (status_badge_html(status) if status else "")
    return (f'<div class="case-card{css}"><div class="case-title">{e(title)}</div>'
            f'<div class="case-meta">{e(meta)}</div><div>{badges}</div></div>')


def timeline_html(items: list[dict]) -> str:
    """items: {"when", "title", "detail" (optional), "state": "done" | "current" | ""}."""
    rows = ""
    for item in items:
        detail = f'<div>{e(item["detail"])}</div>' if item.get("detail") else ""
        rows += (f'<div class="tl-item {e(item.get("state", ""))}">'
                 f'<div class="tl-when">{e(item.get("when", ""))}</div>'
                 f'<div><strong>{e(item["title"])}</strong></div>{detail}</div>')
    return f'<div class="timeline">{rows}</div>'


def checklist_html(items: list[dict]) -> str:
    """items: {"title", "detail" (optional), "done": bool}."""
    rows = ""
    for item in items:
        detail = f'<div class="case-meta">{e(item["detail"])}</div>' if item.get("detail") else ""
        mark = "done" if item.get("done") else ""
        rows += (f'<div class="check {mark}"><span class="check-box"></span>'
                 f'<div><strong>{e(item["title"])}</strong>{detail}</div></div>')
    return rows


def empty_state(message: str, hint: str | None = None) -> None:
    extra = f'<div class="case-meta">{e(hint)}</div>' if hint else ""
    st.markdown(f'<div class="empty">{e(message)}{extra}</div>', unsafe_allow_html=True)


def rule_panel(title: str, body: str, footer: str = "Python rule check, no AI involved") -> None:
    st.markdown(f'<div class="panel panel-rule"><div class="panel-head">Rule check</div>'
                f'<div><strong>{e(title)}</strong></div><div>{e(body)}</div>'
                f'<div class="panel-foot">{e(footer)}</div></div>', unsafe_allow_html=True)


def ai_panel(kind: str, body: str, *, model: str, call_id: int | str, created: str,
             review: str = "UNREVIEWED", confidence: float | None = None) -> None:
    """Show a REAL AI result. model, call_id and created come from the llm_calls record."""
    meter = ""
    if confidence is not None:
        pct = max(0, min(100, round(confidence * 100)))
        meter = (f'<div class="case-meta">Model confidence: {pct}%</div>'
                 f'<div class="meter"><span style="width:{pct}%"></span></div>')
    st.markdown(
        f'<div class="panel panel-ai"><div class="panel-head">AI &middot; {e(kind)} '
        f'{badge("Generated, needs review", "ai")}</div><div>{e(body)}</div>{meter}'
        f'<div class="panel-foot">Model {e(model)} &middot; call #{e(call_id)} &middot; '
        f'{e(created)} &middot; {e(REVIEW_LABEL.get(review, review))}</div></div>',
        unsafe_allow_html=True)


def ai_not_run_panel(kind: str, reason: str) -> None:
    """Honest empty state: no AI result exists. Nothing here is generated."""
    st.markdown(f'<div class="panel panel-ai"><div class="panel-head">AI &middot; {e(kind)} '
                f'{badge("Not run", "ai")}</div><div>{e(reason)}</div></div>',
                unsafe_allow_html=True)


def human_panel(title: str, body: str, *, who: str, when: str) -> None:
    st.markdown(f'<div class="panel panel-human"><div class="panel-head">Human decision</div>'
                f'<div><strong>{e(title)}</strong></div><div>{e(body)}</div>'
                f'<div class="panel-foot">Decided by {e(who)} &middot; {e(when)}</div></div>',
                unsafe_allow_html=True)
