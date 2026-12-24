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
from src import insights
from src.ui_components import (bar_chart, bar_list_html, chart_tone, donut_html, e, empty_state, feed_html, kpi,
                              page_header, panel, queue_row_html, without_page_header, workspace_header)

ASSIGNABLE = ("SUBMITTED", "ACTIVE")  # the statuses Assign Cases offers


def _tabs(names: list[str], state_key: str):
    """Tabs that can be opened on a chosen tab by a button elsewhere (it sets state_key)."""
    wanted = st.session_state.pop(state_key, names[0])
    return st.tabs(names, default=wanted if wanted in names else names[0])


# --- Overview ----------------------------------------------------------------------------


PRIORITY_TONE = {"P1": "terracotta", "P2": "gold", "P3": "forest", "P4": "info"}
PRIORITY_NAME = {"P1": "P1 urgent", "P2": "P2 high", "P3": "P3 normal", "P4": "P4 low"}


def _go_page(page: str, tab_key: str | None = None, tab: str | None = None) -> None:
    st.session_state["page_supervisor"] = page
    if tab_key:
        st.session_state[tab_key] = tab


def _title(icon: str, title: str, note: str = "") -> None:
    side = f'<span class="s">{e(note)}</span>' if note else ""
    st.markdown(f'<div class="panel-t"><span class="t"><span class="i">{e(icon)}</span>{e(title)}</span>{side}</div>',
                unsafe_allow_html=True)


def _attention(db, user_id: int, tracker: dict) -> None:
    pending = decisions.pending_reviews(db, user_id)
    with panel("sup_attention"):
        _title("notification_important", "Needs your decision", f"{len(pending)} proposals waiting")
        if not pending:
            empty_state("No proposal is waiting for a decision.", "Case workers send proposals from the Case Workspace.")
        for r in pending[:5]:
            with st.container(key=f"qrow_rev_{r['rec_id']}"):
                info, act = st.columns([5, 1.1], vertical_alignment="center")
                info.markdown(queue_row_html(r["application_id"], f"{r['kind_label']}: {r['summary']}", r["top_priority"],
                                             r["stage"], None, r["submitted"], f"by {r['author']}"),
                              unsafe_allow_html=True)
                act.button("Decide", key=f"ov_decide_{r['rec_id']}", type="primary", width="stretch",
                           icon=":material/gavel:", on_click=_go_review, args=(r["rec_id"],))
        gaps = tracker["needs_escalation"]
        if gaps:
            st.markdown(f'<div class="panel-t" style="margin-top:.9rem"><span class="t" style="font-size:.9rem">'
                        f'Open P1 issues without an escalation</span><span class="s">{len(gaps)}</span></div>',
                        unsafe_allow_html=True)
            st.markdown(feed_html([{"icon": "priority_high", "tone": "terracotta",
                                    "title": f"{g['application_id']} \u00b7 {g['issue']}",
                                    "meta": f"Case worker {g['case_worker']} \u00b7 detected {g['detected']}"}
                                   for g in gaps[:3]]), unsafe_allow_html=True)


def _decisions_panel(db, user_id: int) -> None:
    trend = insights.decision_trend(db, user_id)
    with panel("sup_decisions"):
        _title("gavel", "Approvals and rejections", "recorded decisions")
        t = trend["totals"]
        if trend["decided"]:
            st.markdown(donut_html([("Approved", t["Approved"], "forest"), ("Rejected", t["Rejected"], "terracotta"),
                                    ("Returned", t["Returned"], "gold")], f"{trend['decided']:,}", "decisions"),
                        unsafe_allow_html=True)
            bar_chart([{"Week": w["week"], "Outcome": k, "Decisions": w[k]} for w in trend["weeks"]
                       for k in ("Approved", "Rejected", "Returned")], "Week", "Decisions", height=150,
                      color_by="Outcome", colors={"Approved": chart_tone("P3"), "Rejected": chart_tone("P1"),
                                                  "Returned": chart_tone("P2")}, stack=True)
        else:
            empty_state("No supervisor decision is recorded yet.",
                        "Approvals, rejections and returns appear here once you decide a proposal.")
        a = trend["actions"]
        st.markdown('<div class="sp-head" style="margin-top:.8rem">Recovery steps proposed by the rules</div>' +
                    bar_list_html([("Approved by a person", a.get("APPROVED", 0), "forest"),
                                   ("Waiting for approval", a.get("PENDING", 0), "gold"),
                                   ("Rejected", a.get("REJECTED", 0), "terracotta")]), unsafe_allow_html=True)


def _summary(db, user_id: int) -> None:
    o = svc.supervisor_overview(db, user_id)
    if o["total_applications"] == 0:
        return empty_state(sp.NO_DATA)
    tracker = svc.escalation_tracker(db, user_id)
    pending = len(decisions.pending_reviews(db, user_id))
    one, two, three, four = st.columns(4)
    kpi(one, "Total applications", o["total_applications"], icon="folder_open",
        note=f"{pending} proposals waiting" if pending else "no proposal waiting")
    kpi(two, "Open issues", o["open_issues"], icon="report", tone="gold",
        note=f"{o['by_priority'].get('P1', 0)} urgent (P1)")
    kpi(three, "Overdue applications", o["overdue_applications"], icon="schedule", tone="terracotta",
        note=f"{tracker['counts']['waiting']} escalations waiting")
    kpi(four, "Actions pending approval", o["actions_pending_approval"], icon="pending_actions", tone="info",
        note="recovery steps to approve")

    left, right = st.columns([1.6, 1], gap="medium")
    with left:
        _attention(db, user_id, tracker)
    with right:
        _decisions_panel(db, user_id)

    left, mid, right = st.columns([1, 1, 1], gap="medium")
    with left, panel("sup_workload"):
        w = svc.workload(db, user_id)
        _title("groups", "Workload", f"{w['unassigned_actions']} steps unassigned")
        if not w["workers"]:
            empty_state("No case workers are recorded.")
        else:
            st.markdown(bar_list_html([(r["case_worker"], r["assigned"] - r["completed"], "accent")
                                       for r in w["workers"]], " open"), unsafe_allow_html=True)
        st.button("Workload detail", key="ov_workload", type="tertiary", icon=":material/arrow_forward:",
                  on_click=_go_page, args=("Overview", "sup_overview_tab", "Workload"))
    with mid, panel("sup_delayed"):
        overdue = svc.overdue_cases(db, user_id)
        _title("hourglass_bottom", "Delayed", f"{len(overdue)} overdue")
        if not overdue:
            empty_state("No application is overdue.")
        else:
            st.markdown(feed_html([{"icon": "schedule", "tone": "terracotta" if not r["reason_recorded"] else "gold",
                                    "title": f"{r['application_id']} \u00b7 {r['stage'].replace('_', ' ').title()}",
                                    "meta": ("No delay reason recorded" if not r["reason_recorded"] else "Reason recorded")
                                            + f" \u00b7 since {r['detected']}"} for r in overdue[:5]]),
                        unsafe_allow_html=True)
        st.button("Overdue and escalated", key="ov_overdue", type="tertiary", icon=":material/arrow_forward:",
                  on_click=_go_page, args=("Applications", "sup_apps_tab", "Overdue and escalated"))
    with right, panel("sup_audit"):
        log = svc.audit_events(db, user_id)["rows"]
        _title("shield", "Audit trail", f"{len(log):,} events")
        if not log:
            empty_state("No audit events are recorded yet.")
        else:
            st.markdown(feed_html([{"icon": "receipt_long", "tone": "ai" if "AI" in r["event"] else "stone",
                                    "title": r["event"].replace("_", " ").capitalize(),
                                    "meta": " \u00b7 ".join(x for x in (r["user"], r["application_id"], r["when"][:16])
                                                     if x and x != "\u2014")}
                                   for r in log[:5]]), unsafe_allow_html=True)
        st.button("Open audit log", key="ov_audit", type="tertiary", icon=":material/arrow_forward:",
                  on_click=_go_page, args=("Audit Logs",))

    left, right = st.columns([1.25, 1], gap="medium")
    with left, panel("sup_usecase"):
        _title("category", "Applications by use case", "open issues per use case")
        st.markdown(bar_list_html([(r["use_case"], r["open_issues"], "forest") for r in o["by_use_case"]]),
                    unsafe_allow_html=True)
        with st.expander("Table view"):
            show_table([{"Use case": r["use_case"], "Applications": r["applications"],
                         "Open issues": r["open_issues"], "Resolved": r["resolved_issues"]} for r in o["by_use_case"]])
    with right, panel("sup_priority"):
        _title("donut_large", "Open issues by priority", "P1 is the most urgent")
        st.markdown(donut_html([(PRIORITY_NAME[p], o["by_priority"].get(p, 0), PRIORITY_TONE[p]) for p in data.PRIORITIES],
                               f"{o['open_issues']:,}", "open issues"), unsafe_allow_html=True)
        st.markdown(bar_list_html([(r["stage"], r["applications"], "accent") for r in insights.stage_pipeline(db, user_id)]),
                    unsafe_allow_html=True)


def render_overview(db, user_id: int) -> None:
    name = db.execute("SELECT display_name FROM users WHERE user_id = ?", (user_id,)).fetchone()
    actions = workspace_header(
        "sup_overview", "Supervisor console", "Overview",
        f"Welcome back{', ' + name[0] if name else ''}. Pending decisions, delays, workload and the audit trail "
        "across every application.",
        chips=[("calendar_today", f"Today {data.demo_date()}"), ("visibility", "All applications")])
    with actions:
        st.button("Reviews", key="ov_go_reviews", type="primary", icon=":material/rule:", width="stretch",
                  on_click=_go_page, args=("Reviews",))
        st.button("Assign cases", key="ov_go_assign", icon=":material/person_add:", width="stretch",
                  on_click=_go_page, args=("Assign Cases",))
    summary, workload = _tabs(["Summary", "Workload"], "sup_overview_tab")
    with without_page_header():
        with summary:
            _summary(db, user_id)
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
