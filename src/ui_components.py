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
              color_by: str | None = None, colors: dict | None = None, stack: bool = False) -> None:
    """A bar chart drawn in the colours of the active theme (Vega-Lite through Altair).
    With color_by and stack=True, bars of the same category are stacked and a legend is shown."""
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
        color = alt.Color(f"{color_by}:N", scale=alt.Scale(domain=domain, range=rng),
                          legend=alt.Legend(orient="bottom", title=None, labelColor=c["text"]) if stack else None)
    cat = alt.X(f"{x}:N", sort=None, title=None) if not horizontal else alt.Y(f"{x}:N", sort="-x", title=None)
    val = alt.Y(f"{y}:Q", title=None, stack=True if stack else None) if not horizontal else alt.X(f"{y}:Q", title=None)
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


# --- Dashboard building blocks (redesign) ---------------------------------------------------
# Every figure passed in comes from the database through the service modules; these helpers only
# draw it. All text is escaped; numbers are formatted here.

TONE_VAR = {"forest": "primary", "terracotta": "danger", "gold": "warning", "stone": "muted",
            "info": "info", "ai": "ai", "accent": "accent"}


def _tone_var(tone: str) -> str:
    return f"var(--{TONE_VAR.get(tone, 'primary')})"


def workspace_header(key: str, eyebrow: str, title: str, subtitle: str | None = None,
                     chips: list[tuple[str, str]] | None = None, actions: bool = True):
    """A compact page header: eyebrow, title, subtitle and fact chips on the left, and a column on
    the right for real action buttons (returned; None when actions=False). Respects
    without_page_header(): inside another page only the subtitle is shown."""
    if not page_titles_on():
        if subtitle:
            st.caption(subtitle)
        return st.container() if actions else None
    box = st.container(key=f"wsh_{key}")
    with box:
        text, right = st.columns([2.4, 1.25], vertical_alignment="center") if actions else (st.container(), None)
        chip_html = "".join(f'<span class="wsh-chip"><span class="i" aria-hidden="true">{e(icon)}</span>{e(label)}</span>'
                            for icon, label in chips or [])
        text.markdown(f'<div class="wsh-eyebrow">{e(eyebrow)}</div>', unsafe_allow_html=True)
        text.title(title)
        text.markdown((f'<div class="wsh-sub">{e(subtitle)}</div>' if subtitle else "")
                      + (f'<div class="wsh-chips">{chip_html}</div>' if chip_html else ""), unsafe_allow_html=True)
    return right


def kpi(column, label: str, value, *, icon: str, tone: str = "forest", note: str | None = None,
        trend: list | None = None, help: str | None = None) -> None:
    """One KPI tile: a real st.metric (label and value stay readable to tests and screen readers),
    with a Material icon, an optional note under the value and an optional sparkline of real data."""
    with column.container(key=f"kpi_{tone}_{''.join(ch for ch in label.lower() if ch.isalnum())[:24]}"):
        st.metric(label, f"{value:,}" if isinstance(value, int) else value, delta=note,
                  delta_color="off", delta_arrow="off", icon=f":material/{icon}:", help=help,
                  chart_data=trend if trend and any(trend) else None, chart_type="area", border=False)


def donut_html(segments: list[tuple[str, int, str]], center: str, caption: str) -> str:
    """A ring chart drawn with CSS from real counts. segments: (label, count, tone)."""
    total = sum(max(0, n) for _, n, _ in segments)
    stops, at = [], 0.0
    for _, n, tone in segments:
        if total and n > 0:
            share = 100 * n / total
            stops.append(f"{_tone_var(tone)} {at:.2f}% {at + share:.2f}%")
            at += share
    ring = ", ".join(stops) if stops else "var(--surface-3) 0 100%"
    legend = "".join(
        f'<li><span class="sw" style="background:{_tone_var(tone)}"></span><span class="lb">{e(label)}</span>'
        f'<b>{n:,}</b><span class="pc">{(100 * n / total if total else 0):.0f}%</span></li>'
        for label, n, tone in segments)
    return (f'<div class="donut-wrap"><div class="donut" role="img" aria-label="{e(caption)}" '
            f'style="background:conic-gradient({ring})"><div class="donut-hole"><b>{e(center)}</b>'
            f'<span>{e(caption)}</span></div></div><ul class="donut-legend">{legend}</ul></div>')


def bar_list_html(rows: list[tuple[str, int, str]], suffix: str = "") -> str:
    """Labelled horizontal bars scaled to the largest real value. rows: (label, count, tone)."""
    top = max((n for _, n, _ in rows), default=0) or 1
    return '<div class="barlist">' + "".join(
        f'<div class="bl-row"><div class="bl-top"><span class="bl-label">{e(label)}</span>'
        f'<span class="bl-val">{n:,}{e(suffix)}</span></div><div class="bl-bar"><span style="width:{max(2, 100 * n / top):.1f}%;'
        f'background:{_tone_var(tone)}"></span></div></div>' for label, n, tone in rows) + '</div>'


def feed_html(items: list[dict]) -> str:
    """An activity feed. items: {"icon", "title", "meta", "tone"}."""
    return '<div class="feed">' + "".join(
        f'<div class="feed-row"><span class="feed-ico" style="color:{_tone_var(i.get("tone", "forest"))}" '
        f'aria-hidden="true">{e(i["icon"])}</span><div><div class="feed-t">{e(i["title"])}</div>'
        f'<div class="feed-m">{e(i["meta"])}</div></div></div>' for i in items) + '</div>'


def queue_row_html(application_id: str, issue: str, priority: str | None, stage: str, status: str | None,
                   updated: str | None, extra: str | None = None) -> str:
    """One row of a case queue: priority marker, application, issue, stage and status chips."""
    p = (priority or "").lower()
    chips = (priority_badge_html(priority) + " " + status_badge_html(status) +
             f' <span class="q-stage"><span class="i" aria-hidden="true">timeline</span>{e(stage)}</span>')
    more = f'<span class="q-extra">{e(extra)}</span>' if extra else ""
    return (f'<div class="q-row"><span class="q-mark {e(p)}" aria-hidden="true"></span><div class="q-main">'
            f'<div class="q-title">{e(application_id)}<span>{e(issue)}</span></div>'
            f'<div class="q-chips">{chips}{more}</div></div>'
            f'<div class="q-when">{e(updated or "")}</div></div>')


def journey_html(stages: list[str], current: int, done: bool = False) -> str:
    """A horizontal stage tracker. current is the index of the stage the application is in."""
    cells = ""
    for i, name in enumerate(stages):
        state = "done" if i < current or done else ("now" if i == current else "")
        cells += (f'<div class="jr-step {state}"><span class="jr-dot" aria-hidden="true"></span>'
                  f'<span class="jr-name">{e(name)}</span></div>')
    label = f"Stage {min(current + 1, len(stages))} of {len(stages)}"
    return f'<div class="journey" role="list" aria-label="{e(label)}">{cells}</div>'


def panel(key: str):
    """A bordered dashboard panel (a keyed container styled as a card)."""
    return st.container(border=True, key=f"tile_{key}")
