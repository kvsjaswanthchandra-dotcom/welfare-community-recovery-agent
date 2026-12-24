"""The screens of the Streamlit dashboard. Each render_* function draws one page.

All numbers come from src/dashboard_data.py, which reads the real SQLite database.
"""

import pandas as pd
import streamlit as st

from src import dashboard_data as data
from src.display_names import clean_rows
from src.ui import priority_badge, show_table, status_badge
from src import insights
from src.ui_components import (bar_list_html, donut_html, empty_state, feed_html, kpi, panel,
                              queue_row_html, workspace_header)


def open_case(application_id: str) -> None:
    """Button action: open one application in the Case Workspace, on its Case record tab.
    The workspace offers only cases this worker may open; anything else falls back to their own."""
    st.session_state["cw_case"] = application_id
    st.session_state["cw_tab"] = "Case record"
    st.session_state["page"] = "Case Workspace"


def open_workspace_recommend(application_id: str | None = None) -> None:
    """Button action: jump to Case Workspace on the Recommend tab."""
    if application_id:
        st.session_state["cw_case"] = application_id
    st.session_state["cw_tab"] = "Recommend"
    st.session_state["page"] = "Case Workspace"


# --- C. case details ----------------------------------------------------------------


def render_case_record(db, user_id: int, application_id: str) -> None:
    """The full record of one case: application, documents, stage history, issues and recovery
    actions. Shown as a tab of the Case Workspace. Scope is checked again in get_case."""
    case = data.get_case(db, application_id, user_id)
    if case is None:
        st.info(f"Application {application_id} was not found.")
        return

    app = case["application"]
    open_issues = [i for i in case["issues"] if i["status"] in data.OPEN_STATUSES]
    top = min((i["priority"] for i in open_issues), default=None)
    header = st.columns(4)
    header[0].metric("Current stage", app["current_stage"].replace("_", " "), border=True)  # spaces let a long stage name wrap between words
    header[1].metric("Application status", app["application_status"].replace("_", " ").title(),
                     border=True)
    header[2].metric("Open issues", len(open_issues), border=True)
    header[3].metric("Most urgent", priority_badge(top) if top else "None", border=True)

    overview, documents, timeline, issues, actions = st.tabs(
        ["Application", "Documents", "Stage history", "Issues and evidence", "Recovery actions"])

    with overview:
        left, right = st.columns(2)
        with left:
            st.subheader("Application")
            show_table([
                {"Field": "Application ID", "Value": app["application_id"]},
                {"Field": "Use case", "Value": app["use_case"]},
                {"Field": "Scheme", "Value": app["scheme_id"]},
                {"Field": "Livelihood sector", "Value": app["livelihood_sector"].replace("_", " ").title()},
                {"Field": "Applied on", "Value": app["application_date"]},
                {"Field": "In current stage since", "Value": app["stage_entered"] or "—"},
                {"Field": "Last updated", "Value": app["last_updated"] or "—"},
            ])
        with right:
            st.subheader("Applicant (protected)")
            show_table([
                {"Field": "Applicant ID", "Value": app["applicant_id"]},
                {"Field": "Name", "Value": app["applicant"]},
                {"Field": "Mobile", "Value": app["mobile"]},
                {"Field": "District", "Value": app["district"]},
                {"Field": "Locality", "Value": app["locality"]},
                {"Field": "Annual household income", "Value": f"{app['annual_household_income']:,.0f}"},
                {"Field": "Bank details", "Value": app["bank_details"]},
                {"Field": "Bank account status", "Value": app["bank_account_status"]},
            ])
        st.caption("Names are shortened, the mobile number is masked, and the date of birth "
                   "and bank numbers are not shown.")

    with documents:
        st.subheader("Documents and validation results")
        st.caption("Results are the issues saved by the recovery engine for each document.")
        if not case["documents"]:
            st.info("No documents are recorded for this application.")
        else:
            show_table([{
                "Required": d["required_type"], "Provided": d["provided_type"] or "—",
                "Issue date": d["issue_date"] or "—", "Status": d["status"].title(),
                "Recorded": d["recorded_at"] or "—",
                "Validation result": ("⚠️ " if d["has_open_issue"] else "") + d["validation"],
            } for d in case["documents"]])

    with timeline:
        st.subheader("Stage event history")
        st.caption("'Not recorded' means nobody recorded it. The system does not guess.")
        if not case["events"]:
            st.info("No stage events are recorded.")
        else:
            show_table([{
                "Date": e["when"], "Event": e["event_type"].replace("_", " ").title(),
                "Stage": e["stage"], "Owner": e["owner"], "Reason": e["reason"],
                "Recorded by": e["recorded_by"],
            } for e in case["events"]])

    with issues:
        st.subheader("Detected issues")
        if not case["issues"]:
            st.success("No issues have been detected for this application.")
        for issue in case["issues"]:
            with st.container(border=True):
                st.markdown(f"**{issue['code']}** · {issue['title']}")
                st.markdown(f"{priority_badge(issue['priority'])} &nbsp;·&nbsp; "
                            f"{status_badge(issue['status'])} &nbsp;·&nbsp; "
                            f"Owner: **{issue['owner']}**")
                st.markdown(f"**Evidence:** {issue['evidence']}")
                dates = f"Detected {issue['detected']}"
                if issue["resolved"]:
                    dates += f" · Resolved {issue['resolved']}"
                st.caption(dates + (f" · Field: {issue['field']}" if issue["field"] else ""))

    with actions:
        st.subheader("Recovery actions")
        render_action_table(case["actions"], empty="No recovery actions for this application.")


def action_rows(actions: list[dict], with_application: bool = False) -> list[dict]:
    rows = []
    for a in actions:
        row = {"Application": a["application_id"]} if with_application else {}
        row.update({
            "Action": a["action_id"], "Issue": f"{a['issue_code']} – {a['issue']}",
            "Priority": priority_badge(a["priority"]), "Type": a["action_type"],
            "Suggested step": a["description"], "Issue owner": a["owner"],
            "Assigned to": a["assigned_to"], "Approval": a["approval_status"].title(),
            "Progress": a["progress"], "Issue status": status_badge(a["issue_status"]),
        })
        rows.append(row)
    return rows


# --- D. recovery actions ------------------------------------------------------------


def render_actions(db, user_id: int) -> None:
    """Every suggested recovery step on the worker's cases. Shown as a tab of My Cases."""
    st.caption("Steps the Python rules suggest for your assigned cases. Select a row to open that case; "
               "proposals to a supervisor are sent from Case Workspace → Recommend.")

    everything = data.list_actions(db, user_id)
    if not everything:
        st.info("No recovery actions are recorded for your assigned cases yet. "
                "Take a case in the **My queue** tab.")
        return

    cards = st.columns(4)
    cards[0].metric("Suggested actions", len(everything), border=True)
    cards[1].metric("Waiting for approval",
                    sum(a["approval_status"] == "PENDING" for a in everything), border=True)
    cards[2].metric("Approved", sum(a["approval_status"] == "APPROVED" for a in everything),
                    border=True)
    cards[3].metric("Completed", sum(a["progress"].startswith("Completed") for a in everything),
                    border=True)

    search_col, approval_col, type_col, priority_col, progress_col = st.columns([1.2, 1, 1.3, 1, 1])
    search = search_col.text_input("Search application ID", placeholder="e.g. APP024", key="act_search")
    approval = approval_col.selectbox("Approval", ["All", "PENDING", "APPROVED", "REJECTED"], key="act_approval")
    action_type = type_col.selectbox("Action type", ["All"] + data.action_type_options(db, user_id), key="act_type")
    priority = priority_col.selectbox("Priority", ["All"] + data.PRIORITIES, key="act_priority")
    progress = progress_col.selectbox("Progress", data.PROGRESS_CHOICES, index=1, key="act_progress")

    actions = data.list_actions(
        db, user_id, search=search,
        approval_status=None if approval == "All" else approval,
        action_type=None if action_type == "All" else action_type,
        priority=None if priority == "All" else priority,
        progress=progress,
    )
    st.markdown(f"**{len(actions)}** of {len(everything)} actions shown")
    if not actions:
        st.info("No recovery actions match these filters.")
        st.button("Go to Case Workspace → Recommend",
                  key="actions_go_workspace_empty",
                  on_click=open_workspace_recommend,
                  args=(everything[0]["application_id"],))
        return
    selection = st.dataframe(
        pd.DataFrame(clean_rows(action_rows(actions, with_application=True))), hide_index=True,
        width="stretch", height=460, on_select="rerun", selection_mode="single-row",
        key="actions_table")
    chosen = selection.selection.rows
    if chosen:
        application_id = actions[chosen[0]]["application_id"]
        left_btn, right_btn, _ = st.columns([1.6, 1.4, 2])
        left_btn.button(f"Open Case Workspace → Recommend ({application_id})",
                        key="actions_open_recommend", type="primary",
                        on_click=open_workspace_recommend, args=(application_id,))
        right_btn.button(f"Open {application_id} in the Case Workspace",
                         key="actions_open_details",
                         on_click=open_case, args=(application_id,))
    else:
        st.button("Go to Case Workspace → Recommend",
                  key="actions_go_workspace",
                  on_click=open_workspace_recommend,
                  args=(actions[0]["application_id"],))


def render_action_table(actions: list[dict], empty: str) -> None:
    if not actions:
        st.info(empty)
        return
    show_table(action_rows(actions))


# --- B. application queue -----------------------------------------------------------


def render_queue_search(db, user_id: int) -> None:
    """Search and filter the applications assigned to this worker (a tab of My Cases)."""
    st.caption("One row per assigned application. The issue shown is the most urgent one that "
               "matches the filters. Select a row to open its case.")

    total = len(data.application_ids(db, user_id))
    if total == 0:
        st.info("No applications are assigned to you yet. Take a case from **My Cases**.")
        return

    search_col, case_col, stage_col, priority_col, status_col = st.columns([1.2, 1.6, 1.3, 1, 1])
    search = search_col.text_input("Search application ID", placeholder="e.g. APP024", key="queue_search")
    use_case = case_col.selectbox("Use case", ["All"] + data.use_case_options())
    stage = stage_col.selectbox("Stage", ["All"] + data.stage_options())
    priority = priority_col.selectbox("Priority", ["All"] + data.PRIORITIES)
    issue_status = status_col.selectbox("Issue status", data.ISSUE_STATUS_CHOICES)

    rows = data.list_queue(
        db, user_id, search=search,
        use_case=None if use_case == "All" else use_case,
        stage=None if stage == "All" else stage,
        priority=None if priority == "All" else priority,
        issue_status=issue_status,
    )
    st.markdown(f"**{len(rows)}** of {total} applications shown")

    if not rows:
        st.info("No applications match these filters. Clear the search or choose "
                "'All' in a filter.")
        return

    table = pd.DataFrame(clean_rows([{
        "Application": r["application_id"],
        "Applicant": r["applicant"],
        "Use case": r["use_case"],
        "Stage": r["stage"],
        "Status": r["application_status"],
        "Detected issue": r["issue"],
        "Priority": priority_badge(r["priority"]),
        "Owner": r["owner"] or "—",
        "Issue status": status_badge(r["issue_status"]),
        "Last updated": r["last_updated"] or "—",
    } for r in rows]))
    selection = st.dataframe(
        table, hide_index=True, width="stretch", height=460,
        on_select="rerun", selection_mode="single-row", key="queue_table",
    )
    chosen = selection.selection.rows
    if chosen:
        application_id = rows[chosen[0]]["application_id"]
        st.button(f"Open {application_id} in the Case Workspace", type="primary",
                  on_click=open_case, args=(application_id,))


# --- A. overview --------------------------------------------------------------------


PRIORITY_TONE = {"P1": "terracotta", "P2": "gold", "P3": "forest", "P4": "info"}
PRIORITY_NAME = {"P1": "P1 urgent", "P2": "P2 high", "P3": "P3 normal", "P4": "P4 low"}


def _go(page: str, tab: str | None = None) -> None:
    st.session_state["page"] = page
    if tab:
        st.session_state["cw_mycases_tab"] = tab


def _queue_panel(db, user_id: int) -> None:
    rows = data.list_queue(db, user_id)
    with panel("cw_queue"):
        st.markdown(f'<div class="panel-t"><span class="t"><span class="i">format_list_numbered</span>Priority queue</span>'
                    f'<span class="s">{len(rows)} applications with open issues, most urgent first</span></div>',
                    unsafe_allow_html=True)
        if not rows:
            return empty_state("No open issues on your cases.", "New issues appear here as the rules find them.")
        for r in rows[:6]:
            with st.container(key=f"qrow_{r['application_id']}"):
                info, act = st.columns([5, 1.05], vertical_alignment="center")
                extra = f"{r['issue_count']} open" if r["issue_count"] > 1 else None
                info.markdown(queue_row_html(r["application_id"], r["issue"], r["priority"], r["stage"].replace("_", " ").title(),
                                             r["issue_status"], r["last_updated"], extra), unsafe_allow_html=True)
                act.button("Open", key=f"ov_open_{r['application_id']}", icon=":material/arrow_forward:",
                           width="stretch", on_click=open_case, args=(r["application_id"],))
        if len(rows) > 6:
            st.button(f"See all {len(rows)} in My Cases", key="ov_all_cases", type="tertiary",
                      icon=":material/arrow_forward:", on_click=_go, args=("My Cases",))


def _actions_panel(db, user_id: int) -> None:
    pending = [a for a in data.list_actions(db, user_id, progress="Not completed")]
    with panel("cw_actions"):
        st.markdown(f'<div class="panel-t"><span class="t"><span class="i">task_alt</span>Recovery follow-ups</span>'
                    f'<span class="s">{len(pending)} not completed</span></div>', unsafe_allow_html=True)
        if not pending:
            return empty_state("No recovery steps are waiting.", "Suggested steps appear when an issue is found.")
        tone = {"PENDING": "gold", "APPROVED": "forest", "REJECTED": "terracotta"}
        st.markdown(feed_html([{
            "icon": "pending_actions" if a["approval_status"] == "PENDING" else "check_circle",
            "tone": tone.get(a["approval_status"], "stone"),
            "title": f"{a['application_id']} \u00b7 {a['description']}",
            "meta": f"{a['priority']} \u00b7 {a['action_type'].replace('_', ' ').title()} \u00b7 "
                    f"approval {a['approval_status'].lower()}"} for a in pending[:5]]), unsafe_allow_html=True)
        st.button("Open recovery actions", key="ov_actions", type="tertiary", icon=":material/arrow_forward:",
                  on_click=_go, args=("My Cases", "Recovery actions"))


def _spark_html(weekly: list[dict]) -> str:
    """Stage movements per week as small columns, drawn from the recorded stage events."""
    top = max((w["movements"] for w in weekly), default=0) or 1
    bars = "".join(f'<div class="sp-col" title="{w["week"]}: {w["movements"]}"><span style="height:{max(4, 100 * w["movements"] / top):.0f}%"></span>'
                   f'<em>{w["week"][:2]}</em></div>' for w in weekly)
    return (f'<div class="sp-head">{sum(w["movements"] for w in weekly):,} stage moves in the last {len(weekly)} weeks</div>'
            f'<div class="spark">{bars}</div>')


def render_overview(db, user_id: int) -> None:
    name = db.execute("SELECT display_name FROM users WHERE user_id = ?", (user_id,)).fetchone()
    overview = data.get_overview(db, user_id)
    actions = workspace_header(
        "cw_overview", "Case worker workspace", "Overview",
        f"Welcome back{', ' + name[0] if name else ''}. Live figures for the applications assigned to you; "
        "open means open or awaiting verification.",
        chips=[("calendar_today", f"Today {data.demo_date()}"), ("lock", "Your assigned cases only")])
    with actions:
        st.button("My cases", key="ov_go_cases", type="primary", icon=":material/assignment_ind:", width="stretch",
                  on_click=_go, args=("My Cases",))
        st.button("Document reviews", key="ov_go_docs", icon=":material/plagiarism:", width="stretch",
                  on_click=_go, args=("Document Reviews",))

    if overview["total_applications"] == 0:
        st.info("No applications are assigned to you yet. Take a case from **My Cases**.")
        return

    by_priority = overview["by_priority"]
    handled = overview["open_issues"] + overview["resolved_issues"]
    one, two, three, four = st.columns(4)
    kpi(one, "Total applications", overview["total_applications"], icon="folder_open",
        note=f"{len(data.list_queue(db, user_id))} with open issues")
    kpi(two, "Open issues", overview["open_issues"], icon="report", tone="gold",
        note=f"{by_priority.get('P1', 0)} urgent (P1)")
    kpi(three, "Resolved issues", overview["resolved_issues"], icon="task_alt", tone="info",
        note=f"{(100 * overview['resolved_issues'] / handled if handled else 0):.0f}% of all issues")
    kpi(four, "Overdue applications", overview["overdue_applications"], icon="schedule", tone="terracotta",
        note="past a stage time limit")

    left, right = st.columns([1.7, 1], gap="medium")
    with left:
        _queue_panel(db, user_id)
    with right:
        with panel("cw_priority"):
            st.markdown('<div class="panel-t"><span class="t"><span class="i">donut_large</span>Open issues by priority</span>'
                        '<span class="s">P1 is the most urgent</span></div>', unsafe_allow_html=True)
            st.markdown(donut_html([(PRIORITY_NAME[p], by_priority.get(p, 0), PRIORITY_TONE[p]) for p in data.PRIORITIES],
                                   f"{overview['open_issues']:,}", "open issues"), unsafe_allow_html=True)
        with panel("cw_pipeline"):
            st.markdown('<div class="panel-t"><span class="t"><span class="i">timeline</span>Where your cases are</span>'
                        '<span class="s">current stage</span></div>', unsafe_allow_html=True)
            st.markdown(bar_list_html([(r["stage"], r["applications"], "accent")
                                       for r in insights.stage_pipeline(db, user_id)]), unsafe_allow_html=True)

    left, right = st.columns([1.7, 1], gap="medium")
    with left:
        _actions_panel(db, user_id)
    with right, panel("cw_activity"):
        st.markdown('<div class="panel-t"><span class="t"><span class="i">history</span>Recent activity</span></div>',
                    unsafe_allow_html=True)
        weekly = insights.stage_activity(db, user_id)
        st.markdown(_spark_html(weekly), unsafe_allow_html=True)
        recent = insights.recent_activity(db, user_id, 4)
        if not recent:
            empty_state("No stage changes are recorded yet.")
        else:
            st.markdown(feed_html([{"icon": "swap_horiz", "tone": "accent", "title": f"{a['application_id']} moved to {a['stage']}",
                                    "meta": a["when"]} for a in recent]), unsafe_allow_html=True)

    with panel("cw_usecase"):
        st.markdown('<div class="panel-t"><span class="t"><span class="i">category</span>Applications by use case</span>'
                    '<span class="s">applications and issues per demonstration use case</span></div>',
                    unsafe_allow_html=True)
        chart, table = st.columns([1, 1.25], gap="large")
        with chart:
            st.markdown(bar_list_html([(e_["use_case"], e_["applications"], "forest") for e_ in overview["by_use_case"]]),
                        unsafe_allow_html=True)
        with table:
            show_table([
                {"Use case": e_["use_case"], "Applications": e_["applications"],
                 "Open issues": e_["open_issues"], "Resolved issues": e_["resolved_issues"]}
                for e_ in overview["by_use_case"]
            ])

    with st.expander("Open issues by type"):
        show_table([
            {"Priority": priority_badge(r["priority"]), "Issue": f"{r['code']} \u2013 {r['issue']}",
             "Open issues": r["open_issues"]}
            for r in overview["by_code"]
        ])
