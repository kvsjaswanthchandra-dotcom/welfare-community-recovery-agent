"""Screens for the Supervisor role (including read-only system monitoring). Each render_* gets (db, user_id).

All figures come from src/staff_service.py. These pages only read; nothing on them
changes the database or the dataset. Synthetic data only.
"""

import streamlit as st

from src import dashboard_data as data
from src import staff_service as svc
from src.ui import (
    empty_state, metric_row, page_header, priority_badge, show_table, status_badge,
)
from src.ui_components import bar_chart, priority_colors, section_head

NO_DATA = "The database has no applications yet. Load the sample data with `python -m src.seed`."


# --- Supervisor ---------------------------------------------------------------------


def render_sup_overview(db, user_id: int) -> None:
    page_header("Overview", "Live figures from the database. Open means open or awaiting "
                            "verification.")
    o = svc.supervisor_overview(db, user_id)
    if o["total_applications"] == 0:
        return empty_state(NO_DATA)
    metric_row([("Total applications", o["total_applications"]),
                ("Open issues", o["open_issues"]),
                ("Overdue applications", o["overdue_applications"]),
                ("Actions pending approval", o["actions_pending_approval"])])
    left, right = st.columns([1.25, 1], gap="large")
    with left, st.container(border=True, key="tile_sup_usecase"):
        section_head("Applications by use case", "category")
        bar_chart([{"Use case": e["use_case"], "Open issues": e["open_issues"]} for e in o["by_use_case"]],
                  "Use case", "Open issues", horizontal=True, height=200)
        show_table([{"Use case": e["use_case"], "Applications": e["applications"],
                     "Open issues": e["open_issues"], "Resolved": e["resolved_issues"]}
                    for e in o["by_use_case"]])
    with right, st.container(border=True, key="tile_sup_priority"):
        section_head("Open issues by priority", "priority_high", "P1 is the most urgent")
        bar_chart([{"Priority": p, "Open issues": n} for p, n in o["by_priority"].items()],
                  "Priority", "Open issues", height=220, color_by="Priority", colors=priority_colors())
        show_table([{"Priority": priority_badge(p), "Open issues": n}
                    for p, n in o["by_priority"].items()])


def render_all_applications(db, user_id: int) -> None:
    page_header("All Applications", "Every application, with its most urgent issue.")
    search_col, stage_col, priority_col = st.columns([1.2, 1.3, 1])
    search = search_col.text_input("Search application ID", placeholder="e.g. APP031")
    stage = stage_col.selectbox("Stage", ["All"] + data.stage_options())
    priority = priority_col.selectbox("Priority", ["All"] + data.PRIORITIES)
    rows = svc.list_all_applications(
        db, user_id, search=search, stage=None if stage == "All" else stage,
        priority=None if priority == "All" else priority)
    total = db.execute("SELECT COUNT(*) FROM applications").fetchone()[0]
    if total == 0:
        return empty_state(NO_DATA)
    st.markdown(f"**{len(rows)}** of {total} applications shown")
    if not rows:
        return empty_state("No applications match these filters.")
    show_table([{
        "Application": r["application_id"], "Applicant": r["applicant"], "Stage": r["stage"],
        "Status": status_badge(r["application_status"]), "Detected issue": r["issue"],
        "Priority": priority_badge(r["priority"]), "Owner": r["owner"] or "—",
        "Issue status": status_badge(r["issue_status"]), "Last updated": r["last_updated"] or "—",
    } for r in rows], height=460)


def render_overdue(db, user_id: int) -> None:
    page_header("Overdue / Escalated Cases",
                "Stage time limits are set in the configuration, not official deadlines.")
    overdue = svc.overdue_cases(db, user_id)
    tracker = svc.escalation_tracker(db, user_id)
    escalations, counts = tracker["escalations"], tracker["counts"]
    metric_row([("Overdue applications", len(overdue)),
                ("Delays with no recorded reason", sum(not r["reason_recorded"] for r in overdue)),
                ("Escalations waiting", counts["waiting"]),
                (f"Waiting over {tracker['response_days']} days", counts["waiting_too_long"])])

    st.subheader("Escalations from case workers")
    st.caption(f"Python flags an escalation that waits more than {tracker['response_days']} days for a decision "
               "(a project setting, not an official deadline). Decide them in Pending Reviews.")
    if not escalations:
        empty_state("No case has been escalated. Case workers send escalations from the Case Workspace.")
    else:
        show_table([{
            "Application": r["application_id"], "Status": status_badge(r["status"]),
            "Case worker": r["case_worker"], "Summary": r["summary"],
            "Submitted": r["submitted"],
            "Days waiting": (f"⚠️ {r['days_waiting']}" if r["response_overdue"] else r["days_waiting"]),
            "Supervisor decision": (f"{r['decision'].title()}: {r['decision_reason']}"
                                    if r["decision"] else "Waiting for a decision"),
        } for r in escalations], height=300)
        st.caption(f"Approved {counts['approved']} · Rejected {counts['rejected']} · "
                   f"Returned {counts['returned']} · Withdrawn {counts['withdrawn']}")

    st.subheader("P1 issues with no escalation")
    st.caption("Open highest-priority issues on applications that have no waiting or approved escalation. "
               "These are not escalated: there is no escalation record for them.")
    if not tracker["needs_escalation"]:
        empty_state("Every open P1 issue is covered by an escalation.")
    else:
        show_table([{"Application": r["application_id"], "Issue": f"{r['code']} – {r['issue']}",
                     "Case worker": r["case_worker"], "Owner": r["owner"], "Status": status_badge(r["status"]),
                     "Detected": r["detected"]} for r in tracker["needs_escalation"]], height=300)

    st.subheader("Overdue applications")
    if not overdue:
        empty_state("No application is overdue.")
    else:
        show_table([{
            "Application": r["application_id"], "Status": status_badge("OVERDUE"),
            "Stage": r["stage"].replace("_", " ").title(), "Recorded owner": r["owner"],
            "Reason": "Recorded" if r["reason_recorded"] else "⚠️ None recorded",
            "Detail": r["detail"], "Detected": r["detected"]} for r in overdue], height=380)



def render_workload(db, user_id: int) -> None:
    page_header("Workload Monitoring", "Recovery actions by the case worker they are assigned to.")
    w = svc.workload(db, user_id)
    metric_row([("Unassigned open actions", w["unassigned_actions"]),
                ("Case workers", len(w["workers"]))])
    st.subheader("Case workers")
    if not w["workers"]:
        empty_state("No case workers are recorded.")
    else:
        bar_chart([{"Case worker": r["case_worker"], "Assigned": r["assigned"]} for r in w["workers"]],
                  "Case worker", "Assigned", horizontal=True, height=max(120, 42 * len(w["workers"])))
        show_table([{"Case worker": r["case_worker"], "Assigned": r["assigned"],
                     "Pending approval": r["pending_approval"],
                     "Approved, not done": r["approved_not_done"], "Completed": r["completed"]}
                    for r in w["workers"]])
    st.subheader("Open issues by owner")
    st.caption("Who holds the next step. UNKNOWN means no owner was recorded.")
    if not w["open_issues_by_owner"]:
        empty_state("There are no open issues.")
    else:
        show_table([{"Owner": r["owner"], "Open issues": r["open_issues"]}
                    for r in w["open_issues_by_owner"]])


def render_audit(db, user_id: int) -> None:
    page_header("Audit Logs", "Recorded actions. The log can be added to but never edited.")
    log = svc.audit_events(db, user_id)
    choice = st.selectbox("Event type", ["All"] + log["event_types"])
    if choice != "All":
        log = svc.audit_events(db, user_id, choice)
    if not log["rows"]:
        return empty_state("No audit events are recorded yet. Only actions that write to the "
                           "log appear here, such as a citizen submitting an application.")
    st.markdown(f"**{len(log['rows'])}** events")
    show_table([{"When": r["when"], "User": r["user"], "Application": r["application_id"],
                 "Event": r["event"], "Details": r["details"]} for r in log["rows"]], height=420)


# --- System monitoring (Supervisor) ---------------------------------------------------------------------


def render_system_overview(db, user_id: int) -> None:
    page_header("System Overview")
    s = svc.system_overview(db, user_id)
    metric_row([("Applications", s["table_counts"]["applications"]),
                ("Users", s["table_counts"]["users"]),
                ("Schemes", f"{s['published_schemes']} open + {s['legacy_schemes']} earlier"),
                ("Today", s["demo_date"])])
    left, right = st.columns(2)
    with left:
        st.subheader("Rows in each table")
        show_table([{"Table": t, "Rows": n} for t, n in s["table_counts"].items()])
    with right:
        st.subheader("Users by role")
        show_table([{"Role": r.replace("_", " ").title(), "Users": n}
                    for r, n in s["users_by_role"].items()])


def render_demo_clock(db, user_id: int) -> None:
    page_header("Reference Date", "All checks and sample dates are counted from this day.")
    c = svc.demo_clock(db, user_id)
    metric_row([("Reference date", c["demo_date"]),
                ("Latest recorded stage event", c["latest_stage_event"] or "None")])
    if c["notice"]:
        st.caption(c["notice"])
    st.info("The clock is read-only here. Changing it would make saved issues out of date, "
            "so it is not offered as a button. To change it, edit "
            "`data/config/demo_settings.json`, then regenerate and reload the dataset.")


def render_dataset(db, user_id: int) -> None:
    page_header("Synthetic Dataset Management",
                "Everything here is made-up data. This page only reads.")
    d = svc.dataset_status(db, user_id)
    metric_row([("Applications in dataset", d["dataset_applications"]),
                ("Loaded in database", d["loaded_from_dataset"]),
                ("Added since (not in dataset)", d["added_since"])])
    left, right = st.columns(2)
    with left:
        st.subheader("Dataset files")
        show_table([{"File": f["file"], "Rows": f["rows"] if f["rows"] is not None else "Missing"}
                    for f in d["files"]])
    with right:
        st.subheader("Applications by use case")
        if d["use_cases"]:
            show_table([{"Use case": k, "Applications": v} for k, v in d["use_cases"].items()])
        else:
            empty_state("The dataset has no cases file.")
    st.subheader("Dataset checks")
    if st.button("Run dataset checks"):
        results = svc.run_dataset_checks(db, user_id)
        show_table([{"Check": k, "Result": "✅ Pass" if v else "❌ Fail"}
                    for k, v in results.items()])
        if all(results.values()):
            st.success("All checks passed.")
        else:
            st.error("Some checks failed.")
    st.caption("Reloading or rebuilding is done from the terminal and is not offered here: "
               "`python -m src.seed` adds anything missing; `python -m src.seed --reset` "
               "backs up and rebuilds the database.")


def render_demo_users(db, user_id: int) -> None:
    page_header("User Accounts",
                "Sample sign-in accounts. Adding or editing users is not implemented.")
    users = svc.list_demo_users(db, user_id)
    if not users:
        return empty_state("No users are recorded.")
    show_table([{"User ID": u["user_id"], "Name": u["name"],
                 "Role": u["role"].replace("_", " ").title(), "Applicant": u["applicant_id"],
                 "Applications": u["applications"] if u["applications"] is not None else "—"}
                for u in users])
    st.caption("Only citizens linked to an applicant record can use the Citizen view.")


def render_health(db, user_id: int) -> None:
    page_header("System Health", "Database integrity, configuration files and integrations. Read-only.")
    h = svc.system_health(db, user_id)
    ok = h["integrity"] == "ok" and h["foreign_key_problems"] == 0
    metric_row([("Database", f"{h['database_file']} · {h['database_kb']} KB"
                 if h["database_kb"] is not None else "Missing"),
                ("Integrity", "✅ OK" if ok else "❌ Problem"),
                ("AI calls recorded", h["ai_calls_recorded"])])
    if not ok:
        st.error(f"Integrity check: {h['integrity']}. Foreign key problems: "
                 f"{h['foreign_key_problems']}.")
    st.subheader("Configuration files")
    show_table([{"File": c["file"], "State": ("✅ " if c["state"] == "OK" else "❌ ") + c["state"]}
                for c in h["config"]])
    st.subheader("Integrations")
    st.caption("No government, bank, SMS or WhatsApp service is connected. "
               "No AI is used to approve or decide anything.")


SUPERVISOR_PAGES = {
    "Overview": render_sup_overview,
    "All Applications": render_all_applications,
    "Overdue / Escalated Cases": render_overdue,
    "Workload Monitoring": render_workload,
    "Audit Logs": render_audit,
}
# Monitoring that used to belong to the retired Demo Admin role. Read-only, Supervisor only.
SYSTEM_PAGES = {
    "System Overview": render_system_overview,
    "System Health": render_health,
}
