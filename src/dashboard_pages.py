"""The screens of the Streamlit dashboard. Each render_* function draws one page.

All numbers come from src/dashboard_data.py, which reads the real SQLite database.
"""

import pandas as pd
import streamlit as st

from src import dashboard_data as data
from src.display_names import clean_rows
from src.ui import priority_badge, show_table, status_badge
from src.ui_components import banner, bar_chart, priority_colors, section_head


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


def render_overview(db, user_id: int) -> None:
    with banner("cw_overview", "Case worker workspace"):
        st.title("Overview")
        st.caption("Live figures from the SQLite database for your assigned cases. Open means open or "
                   "awaiting verification.")
    overview = data.get_overview(db, user_id)

    if overview["total_applications"] == 0:
        st.info("No applications are assigned to you yet. Take a case from **My Cases**.")
        return

    columns = st.columns(4)
    cards = [
        ("Total applications", overview["total_applications"]),
        ("Open issues", overview["open_issues"]),
        ("Resolved issues", overview["resolved_issues"]),
        ("Overdue applications", overview["overdue_applications"]),
    ]
    for column, (label, value) in zip(columns, cards):
        column.metric(label, f"{value:,}", border=True)

    left, right = st.columns(2, gap="large")
    with left, st.container(border=True, key="tile_cw_usecase"):
        section_head("Applications by use case", "category")
        bar_chart([{"Use case": e["use_case"], "Applications": e["applications"]} for e in overview["by_use_case"]],
                  "Use case", "Applications", horizontal=True, height=200)
        show_table([
            {"Use case": e["use_case"], "Applications": e["applications"],
             "Open issues": e["open_issues"], "Resolved issues": e["resolved_issues"]}
            for e in overview["by_use_case"]
        ])
    with right, st.container(border=True, key="tile_cw_priority"):
        section_head("Open issues by priority", "priority_high", "P1 is the most urgent")
        bar_chart([{"Priority": p, "Open issues": n} for p, n in overview["by_priority"].items()],
                  "Priority", "Open issues", height=300, color_by="Priority", colors=priority_colors())

    st.subheader("Open issues by type")
    show_table([
        {"Priority": priority_badge(r["priority"]), "Issue": f"{r['code']} – {r['issue']}",
         "Open issues": r["open_issues"]}
        for r in overview["by_code"]
    ])
