"""Small helpers shared by every page of every role.

The look (colours, fonts, CSS) lives in src/theme.py and the visual components in
src/ui_components.py. Nothing here reads the database.
"""

import pandas as pd
import streamlit as st

from src.display_names import clean_rows
from src.theme import CSS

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


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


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
