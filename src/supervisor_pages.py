"""The Supervisor menu: six places, each grouping related screens as tabs.

  Overview      summary figures and case worker workload
  Applications  filter the list, select a row, and the full application opens below it
  Reviews       proposals waiting for a decision, the evidence and decision form, past decisions
  Assign Cases  give an application to a case worker
  Audit Logs    the append-only log
  System        database, configuration, AI and OCR status (read-only)

The screens themselves are the existing ones (staff_pages, work_pages, dashboard_pages); only how
they are reached changed. Every page still checks the supervisor role in the backend.
"""

import streamlit as st

from src import dashboard_data as data
from src import dashboard_pages, decision_service as decisions, staff_pages as sp, staff_service as svc
from src import work_pages as wp
from src.ui import priority_badge, show_table, status_badge
from src.ui_components import banner, empty_state, page_header, without_page_header

ASSIGNABLE = ("SUBMITTED", "ACTIVE")  # the statuses Assign Cases offers


def _tabs(names: list[str], state_key: str):
    """Tabs that can be opened on a chosen tab by a button elsewhere (it sets state_key)."""
    wanted = st.session_state.pop(state_key, names[0])
    return st.tabs(names, default=wanted if wanted in names else names[0])


# --- Overview ----------------------------------------------------------------------------


def render_overview(db, user_id: int) -> None:
    with banner("sup_overview"):
        page_header("Overview", "Pending reviews, decisions and case monitoring across every application.",
                    eyebrow="Supervisor console")
    summary, workload = st.tabs(["Summary", "Workload"])
    with without_page_header():
        with summary:
            sp.render_sup_overview(db, user_id)
        with workload:
            sp.render_workload(db, user_id)


# --- Applications ------------------------------------------------------------------------


def _go_review(rec_id: int) -> None:
    st.session_state["review_rec"] = rec_id
    st.session_state["page_supervisor"] = "Reviews"
    st.session_state["sup_review_tab"] = "Evidence and decision"


def _go_assign(application_id: str) -> None:
    st.session_state["assign_app"] = application_id
    st.session_state["page_supervisor"] = "Assign Cases"


def _open_application(db, user_id: int, row: dict) -> None:
    """The chosen application in full, with the next steps a supervisor can take on it."""
    application_id = row["application_id"]
    st.session_state["sup_open_app"] = application_id
    st.divider()
    st.subheader(f"Application {application_id}")
    pending = [r for r in decisions.pending_reviews(db, user_id) if r["application_id"] == application_id]
    first, second, _ = st.columns([1.6, 1.4, 2])
    if pending:
        first.button(f"Decide the {pending[0]['kind_label'].lower()}", key="sup_open_review", type="primary",
                     icon=":material/rule:", width="stretch", on_click=_go_review, args=(pending[0]["rec_id"],))
    else:
        first.caption("No case worker proposal is waiting for a decision on this application.")
    if row["application_status"] in ASSIGNABLE:
        second.button("Assign to a case worker", key="sup_open_assign", icon=":material/person_add:",
                      width="stretch", on_click=_go_assign, args=(application_id,))
    dashboard_pages.render_case_record(db, user_id, application_id)


def _all_applications(db, user_id: int) -> None:
    search_col, stage_col, priority_col = st.columns([1.2, 1.3, 1])
    search = search_col.text_input("Search application ID", placeholder="e.g. APP031", key="sup_search")
    stage = stage_col.selectbox("Stage", ["All"] + data.stage_options(), key="sup_stage")
    priority = priority_col.selectbox("Priority", ["All"] + data.PRIORITIES, key="sup_priority")
    total = db.execute("SELECT COUNT(*) FROM applications").fetchone()[0]
    if total == 0:
        return empty_state(sp.NO_DATA)
    rows = svc.list_all_applications(db, user_id, search=search, stage=None if stage == "All" else stage,
                                     priority=None if priority == "All" else priority)
    st.markdown(f"**{len(rows)}** of {total} applications shown")
    if not rows:
        st.session_state.pop("sup_open_app", None)
        return empty_state("No applications match these filters.")
    picked = show_table([{
        "Application": r["application_id"], "Applicant": r["applicant"], "Stage": r["stage"],
        "Status": status_badge(r["application_status"]), "Detected issue": r["issue"],
        "Priority": priority_badge(r["priority"]), "Owner": r["owner"] or "—",
        "Issue status": status_badge(r["issue_status"]), "Last updated": r["last_updated"] or "—",
    } for r in rows], height=min(420, 38 + 35 * len(rows)), on_select="rerun", selection_mode="single-row",
        key="sup_apps_table")
    chosen = [i for i in (picked.selection.rows if picked else []) if i < len(rows)]
    if not chosen:
        st.session_state.pop("sup_open_app", None)
        st.caption("Select a row (the box at the start of it) to open that application here.")
        return
    _open_application(db, user_id, rows[chosen[0]])


def render_applications(db, user_id: int) -> None:
    page_header("Applications", "Filter the list, then select a row to open that application.",
                eyebrow="Supervisor")
    all_tab, overdue_tab = _tabs(["All applications", "Overdue and escalated"], "sup_apps_tab")
    with all_tab:
        _all_applications(db, user_id)
    with overdue_tab, without_page_header():
        sp.render_overdue(db, user_id)


# --- Reviews -----------------------------------------------------------------------------


def render_reviews(db, user_id: int) -> None:
    page_header("Reviews", "Proposals from case workers: read the evidence, decide with a reason, and see "
                           "past decisions.", eyebrow="Supervisor")
    waiting, evidence, history = _tabs(["Waiting", "Evidence and decision", "Decision history"], "sup_review_tab")
    with without_page_header():
        with waiting:
            wp.render_reviews(db, user_id)
        with evidence:
            wp.render_evidence(db, user_id)
        with history:
            wp.render_decision_history(db, user_id)


# --- System ------------------------------------------------------------------------------


def render_system(db, user_id: int) -> None:
    page_header("System", "Read-only status of the database, configuration files, AI and OCR.",
                eyebrow="Supervisor")
    overview, health, ai, schemes = st.tabs(["Overview", "Health", "AI and OCR", "Scheme configuration"])
    with without_page_header():
        with overview:
            sp.render_system_overview(db, user_id)
        with health:
            sp.render_health(db, user_id)
        with ai:
            wp.render_ai_status(db, user_id)
        with schemes:
            wp.render_scheme_config(db, user_id)


SUPERVISOR_MENU = {
    "Overview": render_overview,
    "Applications": render_applications,
    "Reviews": render_reviews,
    "Assign Cases": wp.render_assign,
    "Audit Logs": sp.render_audit,
    "System": render_system,
}
