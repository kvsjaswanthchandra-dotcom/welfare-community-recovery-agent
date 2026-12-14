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


def stat_card_html(label: str, value: object) -> str:
    shown = f"{value:,}" if isinstance(value, int) else e(value)
    long = " long" if len(str(shown)) > 11 else ""
    return f'<div class="stat"><div class="stat-value{long}">{shown}</div><div class="stat-label">{e(label)}</div></div>'


def stat_cards(items: list[tuple[str, object]]) -> None:
    for column, (label, value) in zip(st.columns(len(items)), items):
        column.markdown(stat_card_html(label, value), unsafe_allow_html=True)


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
