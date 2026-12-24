"""Small helpers shared by every page of every role.

The look (colours, fonts, CSS) lives in src/theme.py and the visual components in
src/ui_components.py. Nothing here reads the database.
"""

import pandas as pd
import streamlit as st

from src.display_names import clean_rows
from src.theme import THEMES, css

THEME_KEY = "ui_theme"  # "light" or "dark"; also kept in the page address (?theme=dark) so a refresh keeps it

PRIORITY_BADGE = {"P1": "● P1 Urgent", "P2": "● P2 High", "P3": "● P3 Normal", "P4": "● P4 Low"}

# One wording for every status that staff see. Pending = waiting for a person.
STATUS_BADGE = {
    "OPEN": "● Open",
    "AWAITING_VERIFICATION": "◐ In progress (awaiting verification)",
    "RESOLVED": "✓ Resolved",
    "WAIVED": "○ Waived",
    "PENDING": "◐ Pending",
    "APPROVED": "✓ Approved",
    "REJECTED": "✕ Rejected",
    "SUBMITTED": "● Submitted",
    "ACTIVE": "● In progress",
    "WITHDRAWN_BY_APPLICANT": "○ Withdrawn",
    "CLOSED": "○ Closed",
    "OVERDUE": "! Overdue",
}


# Menu icons (Google Material Symbols), by page name. Pages without one show no icon.
NAV_ICONS = {
    "My Dashboard": ":material/home:",
    "Browse Schemes": ":material/search:",
    "My Applications": ":material/folder_open:",
    "New Application": ":material/edit_document:",
    "Track Application": ":material/timeline:",
    "Fix Checklist": ":material/checklist:",
    "My Messages": ":material/mail:",
    "Overview": ":material/dashboard:",
    "Application Queue": ":material/list_alt:",
    "Case Details": ":material/description:",
    "Recovery Actions": ":material/task_alt:",
    "All Applications": ":material/folder_open:",
    "Applications": ":material/folder_open:",
    "Reviews": ":material/rule:",
    "System": ":material/monitor_heart:",
    "Overdue / Escalated Cases": ":material/schedule:",
    "Workload Monitoring": ":material/groups:",
    "Audit Logs": ":material/history:",
    "System Overview": ":material/dashboard:",
    "System Health": ":material/monitor_heart:",
    "Demo Clock": ":material/calendar_month:",
    "Synthetic Dataset Management": ":material/database:",
    "Synthetic User Management": ":material/manage_accounts:",
    "My Cases": ":material/assignment_ind:",
    "Case Workspace": ":material/fact_check:",
    "Document Reviews": ":material/plagiarism:",
    "Pending Reviews": ":material/rule:",
    "Evidence Review": ":material/find_in_page:",
    "Assign Cases": ":material/person_add:",
    "Decision History": ":material/gavel:",
    "Scheme Configuration": ":material/tune:",
    "AI and OCR Status": ":material/smart_toy:",
    "Configuration / System Health": ":material/monitor_heart:",
}


def nav_icon(page: str) -> str | None:
    return NAV_ICONS.get(page)


def current_theme() -> str:
    """The visitor's theme. Remembered in session state across reruns and pages, and in the
    address bar so reloading the page keeps it. Light is the default."""
    theme = st.session_state.get(THEME_KEY)
    if theme not in THEMES:
        try:
            wanted = st.query_params.get("theme")
        except Exception:  # no browser context (for example in some tests)
            wanted = None
        theme = wanted if wanted in THEMES else "light"
        st.session_state[THEME_KEY] = theme
    return theme


def set_theme(theme: str) -> None:
    if theme not in THEMES:
        return
    st.session_state[THEME_KEY] = theme
    try:
        st.query_params["theme"] = theme
    except Exception:
        pass


def toggle_theme() -> None:
    """Button action: switch between light and dark."""
    set_theme("light" if current_theme() == "dark" else "dark")


def theme_toggle(key: str, *, label: bool = True, stretch: bool = False) -> None:
    """An accessible switch between light and dark mode. The label names the mode it switches to."""
    dark = current_theme() == "dark"
    text = "Light mode" if dark else "Dark mode"
    st.button(text if label else " ", key=f"theme_toggle_{key}", on_click=toggle_theme,
              icon=":material/light_mode:" if dark else ":material/dark_mode:",
              width="stretch" if stretch else "content",
              help=f"Switch to {text.lower()}. Your choice is kept while you use the app.")


def inject_css() -> None:
    st.markdown(css(current_theme()), unsafe_allow_html=True)


def page_header(title: str, caption: str | None = None) -> None:
    from src.ui_components import page_titles_on
    if page_titles_on():
        st.title(title)
    if caption:
        st.caption(caption)


def priority_badge(priority: str | None) -> str:
    return PRIORITY_BADGE.get(priority, "—") if priority else "—"


def status_badge(status: str | None) -> str:
    return STATUS_BADGE.get(status, status.replace("_", " ").title()) if status else "—"


def empty_state(message: str) -> None:
    st.info(message)


def show_table(rows: list[dict], **options):
    """A table. Returns Streamlit's result, so a table shown with on_select can report the chosen row."""
    return st.dataframe(pd.DataFrame(clean_rows(rows)), hide_index=True, width="stretch", **options)


def metric_row(items: list[tuple[str, object]]) -> None:
    """A row of equal metric cards. Streamlit stacks the columns on narrow screens."""
    for column, (label, value) in zip(st.columns(len(items)), items):
        column.metric(label, f"{value:,}" if isinstance(value, int) else value, border=True)
