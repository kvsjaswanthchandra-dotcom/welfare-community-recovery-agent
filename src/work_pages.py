"""Screens for the case worker, supervisor and admin work added in this milestone.

Every panel says where its content came from: Python rules, OCR reading, AI suggestion or a
person's decision. Pages only call the services, which check the role again on every call.
Writes happen inline and then rerun, so no callback holds an old database connection.
"""

import streamlit as st

from src import admin_service, ai_service, case_service as cases, decision_service as decisions
from src import correction_service as corr, document_intelligence as di
from src import citizen_documents, upload_service
from src.case_service import InvalidInput
from src.citizen_service import AccessDenied
from src.ui_components import (
    ai_not_run_panel, ai_panel, badge, e, empty_state, human_panel, page_header, priority_badge_html,
    rule_panel, section_head, stat_cards,
)
from src.display_names import clean
from src.ui import show_table

SEVERITY_TONE = {"PROBLEM": "terracotta", "WARNING": "gold", "INFO": "stone"}
SOURCE_LABEL = {"PYTHON": "Python rule", "OCR": "OCR reading", "AI": "AI suggestion"}
REVIEW_LABEL = {"PROPOSED": "Awaiting your review", "CONFIRMED": "Confirmed by case worker",
                "DISMISSED": "Dismissed by case worker"}
HUMAN_NOTE = "Nothing below is a decision until a person confirms it."


def _guard(action):
    """Run a write. Show a friendly message for expected problems; True on success."""
    try:
        action()
        return True
    except (InvalidInput, AccessDenied, ValueError) as problem:
        st.error(str(problem))
        return False


def _ai_button(label: str, key: str, run, kind: str, db, scope) -> None:
    """A button that asks the AI service for one suggestion and shows it, labelled as AI.
    `scope` ties the shown result to the case/file on screen. Nothing is saved or decided."""
    if st.button(label, key=key, icon=":material/auto_awesome:"):
        with st.spinner("Asking the AI service..."):
            try:
                st.session_state[f"{key}_result"] = (scope, run())
            except (InvalidInput, AccessDenied, ValueError) as problem:
                st.session_state.pop(f"{key}_result", None)
                st.error(str(problem))
    shown = st.session_state.get(f"{key}_result")
    if shown and shown[0] == scope:
        _show_ai(shown[1], kind, db)


def _show_ai(result, kind: str, db) -> None:
    if result is None:
        return
    if result["status"] == "NOT_CONNECTED":
        ai_not_run_panel(kind, ai_service.NOT_CONNECTED_TEXT)
    elif result["status"] != "OK":
        ai_not_run_panel(kind, f"The AI did not give a usable answer ({result['status'].lower().replace('_', ' ')}). "
                               f"{result.get('message') or ''} Nothing was generated.")
    else:
        body = result["result"]["text"] + ("\n• " + "\n• ".join(result["result"]["points"]) if result["result"]["points"] else "")
        ai_panel(kind, body, model=result["model"], call_id=result["call_id"], created=result["created_at"])


def _pick_case(db, user_id, key: str, ids: list[str]) -> str | None:
    if not ids:
        return None
    if st.session_state.get(key) not in ids:
        st.session_state[key] = ids[0]
    return st.selectbox("Application", ids, key=key)


# --- Case Worker ------------------------------------------------------------------------


def render_my_cases(db, user_id: int) -> None:
    page_header("My Cases", "Applications assigned to you, and open applications nobody has taken yet.",
                eyebrow="Case Worker")
    q = cases.queue(db, user_id)
    stat_cards([("Assigned to me", len(q["mine"])), ("Unassigned and open", len(q["unassigned"])),
                ("Waiting for supervisor", sum(1 for r in q["mine"] if r["waiting_for_supervisor"]))])
    names = ["My queue", "Search and filter", "Recovery actions"]
    wanted = st.session_state.pop("cw_mycases_tab", names[0])  # set by the Overview's links
    queue_tab, search_tab, actions_tab = st.tabs(names, default=wanted if wanted in names else names[0])
    from src import dashboard_pages
    with actions_tab:
        dashboard_pages.render_actions(db, user_id)
    with search_tab:
        if q["mine"]:
            dashboard_pages.render_queue_search(db, user_id)
        else:
            empty_state("No application is assigned to you.", "Take one in the My queue tab.")
    with queue_tab:
        _my_queue(db, user_id, q)


def _case_card_html(r: dict, *, assigned: bool) -> str:
    """One queue entry: priority, workflow stage, open issues and who it is waiting for."""
    tone = (r.get("top_priority") or "none").lower()
    issues = r["open_issues"]
    chips = [priority_badge_html(r["top_priority"]) if r.get("top_priority") else badge("No open issue", "stone"),
             badge(f"{issues} open issue{'s' if issues != 1 else ''}", "terracotta" if issues else "stone"),
             badge(r["stage"], "info")]
    if r.get("waiting_for_supervisor"):
        chips.append(badge("With supervisor: " + ", ".join(r["waiting_for_supervisor"]), "ai"))
    if not assigned and r.get("new_submission"):
        chips.append(badge("New submission", "forest"))
    icon = "assignment_ind" if assigned else "inbox"
    return (f'<div class="cq"><span class="cq-ico {e(tone)}" aria-hidden="true">{icon}</span><div class="cq-body">'
            f'<div class="cq-title">{e(r["application_id"])}<span>{e(r["scheme"])}</span></div>'
            f'<div class="cq-chips">{" ".join(chips)}</div></div></div>')


def _my_queue(db, user_id: int, q: dict) -> None:
    section_head("Assigned to me", "assignment_ind", f"{len(q['mine'])} open" if q["mine"] else None)
    if not q["mine"]:
        empty_state("No application is assigned to you.", "Take one from the list below.")
    for r in q["mine"]:
        with st.container(border=True, key=f"casecard_mine_{r['application_id']}"):
            info, action = st.columns([5, 1.3], vertical_alignment="center")
            info.markdown(_case_card_html(r, assigned=True), unsafe_allow_html=True)
            if action.button("Open case", key=f"open_{r['application_id']}", type="primary", width="stretch",
                             icon=":material/open_in_new:"):
                st.session_state["cw_case"] = r["application_id"]
                st.session_state["page"] = "Case Workspace"
                st.rerun()
    section_head("Unassigned", "inbox", f"{len(q['unassigned'])} waiting" if q["unassigned"] else None)
    if not q["unassigned"]:
        empty_state("Nothing is waiting to be taken.")
    for r in q["unassigned"][:30]:
        with st.container(border=True, key=f"casecard_free_{r['application_id']}"):
            info, action = st.columns([5, 1.3], vertical_alignment="center")
            info.markdown(_case_card_html(r, assigned=False), unsafe_allow_html=True)
            if action.button("Take this case", key=f"claim_{r['application_id']}", width="stretch",
                             icon=":material/add_task:"):
                if _guard(lambda: cases.claim(db, user_id, r["application_id"])):
                    st.session_state["cw_case"] = r["application_id"]
                    st.rerun()


def _finding_card(db, user_id, f, analysis_index: int) -> None:
    tone = SEVERITY_TONE[f["severity"]]
    st.markdown(f"{badge(SOURCE_LABEL[f['source']], 'ai' if f['source'] == 'AI' else 'forest')} "
                f"{badge(f['severity'].title(), tone)} {badge(REVIEW_LABEL[f['review_status']], 'stone')}",
                unsafe_allow_html=True)
    st.write(f["message"])
    if f["expected"] or f["observed"]:
        st.caption(f"Expected: {f['expected'] or '—'} · Found: {f['observed'] or '—'}")
    if f["review_status"] == "PROPOSED":
        c = st.columns([1, 1, 3])
        if c[0].button("Confirm", key=f"conf_{f['finding_id']}"):
            if _guard(lambda: di.review_finding(db, user_id, f["finding_id"], "CONFIRMED")):
                st.rerun()
        if c[1].button("Dismiss", key=f"dism_{f['finding_id']}"):
            if _guard(lambda: di.review_finding(db, user_id, f["finding_id"], "DISMISSED")):
                st.rerun()
    elif f["review_note"]:
        st.caption(f["review_note"])


def _citizen_check_expander(db, user_id, file_id) -> None:
    """What the citizen's own pre-submission check found (Python, OCR, AI suggestion). Not a verification."""
    try:
        c = citizen_documents.staff_check_for_file(db, user_id, file_id)
    except AccessDenied:
        return
    if c is None:
        return
    with st.expander("Citizen's pre-submission check (not a verification)"):
        for i in c["python"]:
            st.markdown(f"- **{i['status'].title()}** {i['label']}: {i['detail']}")
        o = c["ocr"]
        st.caption(f"OCR: {o['status'].replace('_', ' ').lower()}" + (f", confidence {o['confidence']:.0%}" if o["confidence"] else ""))
        if o["text"]:
            st.code(o["text"], language=None)
        if c["ai_status"] == "OK":
            a = c["ai"]
            ai_panel("Document analysis (suggestion for the citizen)", f"{a['category_explanation']} {a['explanation']} "
                     f"Suggested: {a['suggested_action'].replace('_', ' ').lower()}.",
                     model=ai_service.get_model(), call_id=c["ai_call_id"], created=c["created_at"])
        elif c["ai_status"] != "NOT_RUN":
            st.caption(f"AI analysis status: {c['ai_status']}.")


def _documents_tab(db, user_id, application_id, file) -> None:
    st.caption("Three different things appear here and they are kept apart: Python rule checks, "
               "OCR text reading (a machine reading, can be wrong), and AI suggestions. " + HUMAN_NOTE)
    st.write("OCR engine: " + (di.OCR_ENGINE_NAME if di.ocr_available() else "not installed")
             + " · AI: " + ("connected" if ai_service.is_connected() else "not connected"))
    if not file["files"]:
        empty_state("No uploaded files for this application.",
                    "Older sample records only have recorded document details, not files.")
    for f in file["files"]:
        with st.container(border=True, key=f"file_{f['file_id']}"):
            st.markdown(f"**{f['required_type'].replace('_', ' ').title()}** · {f['original_name']} · "
                        f"{f['size_bytes'] // 1024 or 1} KB")
            if f["mime_type"].startswith("image/"):
                try:
                    data, _ = upload_service.read_file_for_staff(db, user_id, f["file_id"])
                    st.image(data, width=360)
                except AccessDenied as problem:
                    st.caption(str(problem))
            _citizen_check_expander(db, user_id, f["file_id"])
            if st.button("Analyse this document", key=f"analyse_{f['file_id']}",
                         help="Runs OCR, the Python comparison and, if connected, an AI reading."):
                with st.spinner("Reading the document (first OCR run can take about ten seconds)..."):
                    if _guard(lambda: di.analyse_file(db, user_id, f["file_id"])):
                        st.rerun()
            a = di.latest_analysis(db, user_id, f["file_id"])
            if a is None:
                st.caption("Not analysed yet.")
                continue
            o = a["ocr"]
            st.markdown(f"**OCR reading** — {o['status'].replace('_', ' ').lower()} · "
                        f"{'PDF text layer' if o['method'] == 'PDF_TEXT_LAYER' else 'image OCR'}"
                        + (f" · average confidence {o['confidence']:.0%}" if o["confidence"] else ""))
            if o["note"]:
                st.caption(o["note"])
            if o["text"]:
                with st.expander("Text the OCR read"):
                    st.code(o["text"], language=None)
            fl = a["fields"]
            if o["text"]:
                st.caption(f"Python read from that text: name {fl['name'] or '—'}, date {fl['issue_date'] or '—'}.")
                _ai_button("Ask AI to compare this OCR text with the application", f"ai_ocr_{f['file_id']}",
                           lambda fid=f["file_id"]: cases.ai_ocr_review(db, user_id, application_id, fid),
                           "OCR text review (possible inconsistencies)", db, f["file_id"])
            if a["ai_status"] == "OK":
                ai = a["ai"]
                ai_panel("Document inspection",
                         f"Looks like: {ai['document_type_seen'] or 'unknown'}. Legibility: {ai['legibility'].lower().replace('_', ' ')}. "
                         f"Name seen: {ai['visible_name'] or '—'}. Signature visible: {ai['signature_visible']}. "
                         f"Stamp visible: {ai['stamp_or_seal_visible']}. {ai['limitations']}",
                         model=ai_service.get_model(), call_id=a["ai_call_id"], created=a["created_at"])
            elif a["ai_status"] == "NOT_CONNECTED":
                ai_not_run_panel("Document inspection", ai_service.NOT_CONNECTED_TEXT)
            elif a["ai_status"] != "NOT_RUN":
                ai_not_run_panel("Document inspection", f"The AI call did not produce a usable reading ({a['ai_status']}).")
            if not a["findings"]:
                st.success("No findings were raised.")
            for fd in a["findings"]:
                with st.container(border=True):
                    _finding_card(db, user_id, fd, a["analysis_id"])


def _similar_tab(db, user_id, application_id) -> None:
    found = cases.similar_cases(db, user_id, application_id)
    rule_panel("Previous resolved cases", f"{len(found)} earlier resolved case(s) with the same issue were found in the records."
               if found else "No earlier resolved case with the same issue exists in the records.",
               "Database lookup, nothing generated")
    if found:
        show_table([{"Application": c["application_id"], "Issue": c["issue"], "Scheme": c["scheme"],
                     "Resolved": c["resolved_on"], "Days": c["days_to_resolve"],
                     "How it was handled": c["how_it_was_handled"]} for c in found])
        if st.button("Ask AI to summarise these cases", key="ai_similar"):
            st.session_state["ai_similar_result"] = (application_id, cases.ai_similar_summary(db, user_id, application_id))
        shown = st.session_state.get("ai_similar_result")
        if shown and shown[0] == application_id:
            _show_ai(shown[1], "Summary of previous cases", db)
            if shown[1] and shown[1]["status"] == "OK" and shown[1]["result"]["cited_cases"]:
                st.caption("Cases the AI relied on: " + ", ".join(shown[1]["result"]["cited_cases"]))


def _notes_tab(db, user_id, application_id, file) -> None:
    if st.button("Ask AI for a case summary draft", key="ai_summary"):
        st.session_state["ai_summary_result"] = (application_id, cases.ai_case_summary(db, user_id, application_id))
    shown = st.session_state.get("ai_summary_result")
    seed_text, call_id = "", None
    if shown and shown[0] == application_id:
        _show_ai(shown[1], "Case summary draft", db)
        if shown[1] and shown[1]["status"] == "OK":
            seed_text, call_id = shown[1]["result"]["text"], shown[1]["call_id"]
    _ai_button("Ask AI to summarise the investigation so far", "ai_history",
               lambda: cases.ai_history_summary(db, user_id, application_id), "Investigation summary", db, application_id)
    with st.form("note_form", clear_on_submit=True):
        body = st.text_area("Investigation note", value=seed_text, key="note_body",
                            help="Your own words. An AI draft above is only a starting point.")
        if st.form_submit_button("Save note"):
            if _guard(lambda: cases.add_note(db, user_id, application_id, body, ai_call_id=call_id)):
                st.rerun()
    for n in file["notes"]:
        human_panel("Investigation note" + (" (started from an AI draft)" if n["started_as_ai_draft"] else ""),
                    n["body"], who=n["author"], when=n["created_at"].replace("T", " "))


def _correction_tab(db, user_id, application_id, file) -> None:
    st.caption("The citizen sees a message only after you verify its exact wording. Drafts stay private.")
    findings = [f for f in file["findings"] if f["review_status"] != "DISMISSED"]
    options = {"No specific finding": None} | {f"{SOURCE_LABEL[f['source']]}: {f['message'][:70]}": f["finding_id"] for f in findings}
    pick = st.selectbox("About", list(options), key="corr_about")
    if st.button("Ask AI to draft a message", key="ai_corr"):
        about = next((f["message"] for f in findings if f["finding_id"] == options[pick]), "a problem with the application")
        facts = {"problem_to_fix": about, "scheme": cases.case_facts(db, application_id)["scheme"]}
        st.session_state["ai_corr_result"] = (application_id, ai_service.draft_text(db, user_id, ai_service.CORRECTION, application_id, facts))
    shown = st.session_state.get("ai_corr_result")
    seed_text, call_id = "", None
    if shown and shown[0] == application_id:
        _show_ai(shown[1], "Correction message draft", db)
        if shown[1]["status"] == "OK":
            seed_text, call_id = shown[1]["result"]["text"], shown[1]["call_id"]
    with st.form("corr_form", clear_on_submit=True):
        text = st.text_area("Message to the citizen (draft)", value=seed_text, key="corr_text")
        if st.form_submit_button("Save draft"):
            if _guard(lambda: cases.draft_correction(db, user_id, application_id, text, options[pick], call_id)):
                st.rerun()
    for c in file["corrections"]:
        with st.container(border=True, key=f"corr_{c['correction_id']}"):
            st.markdown(badge(c["status"].title(), "forest" if c["status"] == "VERIFIED" else "stone"), unsafe_allow_html=True)
            if c["status"] == "DRAFT":
                edited = st.text_area("Wording", c["draft_text"], key=f"corr_edit_{c['correction_id']}")
                b = st.columns([1, 1, 3])
                if b[0].button("Verify and send to citizen", key=f"verify_{c['correction_id']}", type="primary"):
                    if _guard(lambda: cases.verify_correction(db, user_id, c["correction_id"], edited)):
                        st.rerun()
                if b[1].button("Discard", key=f"discard_{c['correction_id']}"):
                    if _guard(lambda: cases.withdraw_correction(db, user_id, c["correction_id"])):
                        st.rerun()
            else:
                st.write(c["final_text"] or c["draft_text"])
                if c["status"] == "VERIFIED":
                    st.caption(f"Verified {c['verified_at'][:16].replace('T', ' ')}. Visible to the citizen.")
                    if st.button("Withdraw", key=f"withdraw_c_{c['correction_id']}"):
                        if _guard(lambda: cases.withdraw_correction(db, user_id, c["correction_id"])):
                            st.rerun()
    _replies_section(db, user_id, application_id, file)


def _replies_section(db, user_id, application_id, file) -> None:
    replies = corr.responses(db, user_id, application_id)
    if not replies:
        return
    st.markdown("#### Citizen replies")
    st.caption("Open the new file in Documents and run the analysis if you want a second look. Your decision below is the record.")
    for r in replies:
        with st.container(border=True, key=f"reply_{r['response_id']}"):
            tone = {"SUBMITTED": "gold", "ACCEPTED": "forest", "NOT_ACCEPTED": "terracotta"}[r["status"]]
            st.markdown(f"{badge(r['status'].replace('_', ' ').title(), tone)} **{r['required_type'].replace('_', ' ').title()}** "
                        f"· {r['original_name']} · sent {r['submitted_at'][:16].replace('T', ' ')}", unsafe_allow_html=True)
            if r["citizen_note"]:
                st.caption(f"Citizen's note: {r['citizen_note']}")
            if r["status"] == "SUBMITTED":
                note = st.text_area("Your verification note (required, at least 10 characters)", key=f"outnote_{r['response_id']}",
                                    placeholder="Example: The new land record shows the full name and the same survey number, so it is accepted.",
                                    help=REASON_HELP)
                b = st.columns([1, 1, 3])
                for col, outcome, label in ((b[0], "ACCEPTED", "Accept"), (b[1], "NOT_ACCEPTED", "Not accepted")):
                    if col.button(label, key=f"out_{outcome}_{r['response_id']}", type="primary" if outcome == "ACCEPTED" else "secondary"):
                        if _guard(lambda: corr.record_outcome(db, user_id, r["response_id"], outcome, note)):
                            st.rerun()
            else:
                st.write(r["outcome_note"])
                st.caption(f"Recorded {r['verified_at'][:16].replace('T', ' ')}.")


def _recommend_tab(db, user_id, application_id, file) -> None:
    st.caption("A recommendation is a proposal. The supervisor decides. Nothing changes until they do.")
    if st.button("Ask AI for a recommendation draft", key="ai_rec"):
        st.session_state["ai_rec_result"] = (application_id, cases.ai_recommendation_draft(db, user_id, application_id))
    shown = st.session_state.get("ai_rec_result")
    seed_summary, seed_why, call_id = "", "", None
    if shown and shown[0] == application_id:
        _show_ai(shown[1], "Recommendation draft", db)
        if shown[1]["status"] == "OK":
            seed_summary, call_id = shown[1]["result"]["text"][:400], shown[1]["call_id"]
            seed_why = "\n".join(shown[1]["result"]["points"]) or shown[1]["result"]["text"]
    _ai_button("Ask AI to prepare an escalation summary", "ai_escalation",
               lambda: cases.ai_escalation_summary(db, user_id, application_id), "Escalation summary draft", db, application_id)
    with st.form("rec_form"):
        kind = st.selectbox("Type", cases.REC_KINDS, format_func=lambda k: cases.KIND_LABEL[k], key="rec_kind")
        outcome = st.radio("Proposed outcome (application outcome only)", ["APPROVE", "REJECT"],
                           format_func=str.title, horizontal=True, key="rec_outcome")
        summary = st.text_input("Summary", value=seed_summary, key="rec_summary")
        why = st.text_area("Reasons and evidence", value=seed_why, key="rec_why")
        if st.form_submit_button("Send to supervisor"):
            if _guard(lambda: cases.submit_recommendation(db, user_id, application_id, kind, summary, why,
                                                          outcome if kind == "APPLICATION_OUTCOME" else None, call_id)):
                st.rerun()
    for r in file["recommendations"]:
        with st.container(border=True, key=f"rec_{r['rec_id']}"):
            st.markdown(f"**{r['kind_label']}**" + (f" · proposes to {r['proposed_outcome'].lower()}" if r["proposed_outcome"] else "")
                        + f" · {badge(r['status'].title(), 'stone')}", unsafe_allow_html=True)
            st.write(r["summary"])
            if r["decision"]:
                human_panel(r["decision"]["decision"].title() + " by supervisor", r["decision"]["reason"],
                            who="Supervisor", when=r["decision"]["decided_at"].replace("T", " "))
            elif r["status"] == "SUBMITTED" and st.button("Withdraw", key=f"wd_{r['rec_id']}"):
                if _guard(lambda: cases.withdraw_recommendation(db, user_id, r["rec_id"])):
                    st.rerun()


REASON_HELP = ("Write what you checked and why you decided this, in one or two sentences. It is saved permanently "
               "in the history and read by the supervisor (and by the citizen where the box says so). "
               "Words like \"ok\" or \"done\" are not enough: at least 10 characters are required.")
ISSUE_REASON_EXAMPLE = ("Example (resolved): Phoned the applicant on 14 Dec; the delay was a missing income certificate, "
                        "which is now uploaded.  Example (waive): Duplicate of the P1 delay issue on this stage.")

ISSUE_STATUS_LABEL = {"OPEN": "Open", "AWAITING_VERIFICATION": "Fix waiting for your check"}
ISSUE_EVENT_LABEL = {"ISSUE_AWAITING_VERIFICATION": "Fix detected, waiting for a check",
                     "ISSUE_VERIFIED_RESOLVED": "Verified as resolved", "ISSUE_WAIVED": "Waived",
                     "ISSUE_REOPENED": "Reopened", "ISSUE_RESOLVED": "Resolved after citizen reply"}


def _issue_row(db, user_id: int, issue: dict) -> None:
    """One open issue with the case worker's verification controls. Python detects; a person decides."""
    waiting = issue["status"] == "AWAITING_VERIFICATION"
    st.markdown(f"{priority_badge_html(issue['priority'])} **{clean(issue['title'])}** · "
                f"{ISSUE_STATUS_LABEL.get(issue['status'], issue['status'])} — {clean(issue['evidence'])}",
                unsafe_allow_html=True)
    choices = {"RESOLVE": "Verified: resolved", "WAIVE": "Waive (not needed)"}
    if waiting:
        choices["REOPEN"] = "Not fixed: reopen"
    with st.expander("Verify this issue", expanded=False):
        with st.form(f"verify_issue_{issue['issue_id']}", clear_on_submit=True):
            # No preselected outcome: the form clears even after a refused submit, so a default
            # would let a second click record "resolved" without the worker choosing it.
            outcome = st.radio("Outcome", list(choices), format_func=choices.get, horizontal=True,
                               key=f"vi_outcome_{issue['issue_id']}", index=None)
            note = st.text_area("Reason (required, at least 10 characters)", key=f"vi_note_{issue['issue_id']}",
                                placeholder=ISSUE_REASON_EXAMPLE, help=REASON_HELP)
            if st.form_submit_button("Record outcome", type="primary"):
                if _guard(lambda: cases.verify_issue(db, user_id, issue["issue_id"], outcome, note)):
                    st.success("Recorded.")
                    st.rerun()


def render_workspace(db, user_id: int) -> None:
    page_header("Case Workspace", "Review the evidence, record your findings and propose what should happen.",
                eyebrow="Case Worker")
    q = cases.queue(db, user_id)
    ids = [r["application_id"] for r in q["mine"]]
    wanted = st.session_state.get("cw_case")
    if wanted and wanted not in ids and wanted in [r["application_id"] for r in q["unassigned"]]:
        ids = [wanted] + ids
    application_id = _pick_case(db, user_id, "cw_case", ids)
    if application_id is None:
        return empty_state("You have no assigned case.", "Take one from My Cases.")
    if cases.assignee(db, application_id) is None:
        # Before it is taken, only the masked summary is shown (phase 1): no contact details,
        # profile, submitted form or documents.
        summary = cases.unassigned_summary(db, user_id, application_id)
        st.info("This application has no case worker yet. Only a summary is shown until you take it; "
                "take it to open the full details and documents.")
        stat_cards([("Stage", summary["stage"]), ("Open issues", summary["open_issues"]),
                    ("Most urgent", summary["top_priority"] or "—"), ("Files submitted", summary["files_submitted"])])
        st.markdown(clean(f"**{summary['application_id']}** · {summary['scheme']} · applicant {summary['applicant']}"))
        if st.button("Take this case", key="take_here"):
            if _guard(lambda: cases.claim(db, user_id, application_id)):
                st.rerun()
        return
    file = cases.case_file(db, user_id, application_id)
    app = file["case"]["application"]
    open_issues = [i for i in file["case"]["issues"] if i["status"] in ("OPEN", "AWAITING_VERIFICATION")]
    stat_cards([("Stage", app["current_stage"]), ("Open issues", len(open_issues)),
                ("Files uploaded", len(file["files"])), ("Findings to review", sum(1 for f in file["findings"] if f["review_status"] == "PROPOSED"))])
    tab_names = ["Overview", "Documents and findings", "Case record", "Previous cases", "Notes", "Message to citizen",
                 "Recommend"]
    wanted_tab = st.session_state.pop("cw_tab", "Overview")
    tabs = st.tabs(tab_names, default=wanted_tab if wanted_tab in tab_names else "Overview")
    with tabs[0]:
        st.markdown(clean(f"**{app['application_id']}** · {app['scheme_id']} · applicant {app['applicant']} · {app['district']}"))
        rule_panel("Open issues found by the Python monitor",
                   "; ".join(f"{i['priority']} {i['title']}" for i in open_issues) or "No open issues.")
        for i in open_issues:
            _issue_row(db, user_id, i)
        history = cases.issue_history(db, user_id, application_id)
        if history:
            with st.expander(f"Issue history ({len(history)})"):
                show_table([{"When": h["when"], "By": h["by"], "Event": ISSUE_EVENT_LABEL.get(h["event"], h["event"]),
                             "Details": h["details"]} for h in history])
        if file["submitted"]:
            st.caption(f"Submitted by the citizen on {file['submitted']['submitted_at'][:10]}.")
    with tabs[1]:
        _documents_tab(db, user_id, application_id, file)
    with tabs[2]:
        from src import dashboard_pages
        dashboard_pages.render_case_record(db, user_id, application_id)
    with tabs[3]:
        _similar_tab(db, user_id, application_id)
    with tabs[4]:
        _notes_tab(db, user_id, application_id, file)
    with tabs[5]:
        _correction_tab(db, user_id, application_id, file)
    with tabs[6]:
        _recommend_tab(db, user_id, application_id, file)


# --- Supervisor -------------------------------------------------------------------------


def render_reviews(db, user_id: int) -> None:
    page_header("Pending Reviews", "Case worker recommendations waiting for your decision.", eyebrow="Supervisor")
    pending = decisions.pending_reviews(db, user_id)
    stat_cards([("Waiting", len(pending)), ("Escalations", sum(1 for r in pending if r["kind"] == "ESCALATION")),
                ("Outcome proposals", sum(1 for r in pending if r["kind"] == "APPLICATION_OUTCOME"))])
    if not pending:
        empty_state("No recommendation is waiting.", "Case workers send proposals from their Case Workspace.")
    for r in pending:
        with st.container(border=True, key=f"pend_{r['rec_id']}"):
            cols = st.columns([5, 2])
            cols[0].markdown(clean(f"**{r['kind_label']}** · {r['application_id']} · {r['stage']}  \n{r['summary']}  \n"
                                   f"From {r['author']} · {r['submitted']}") + (" · partly drafted with AI" if r["ai_assisted"] else ""))
            if cols[1].button("Review evidence", key=f"review_{r['rec_id']}"):
                st.session_state["review_rec"] = r["rec_id"]
                st.session_state["page_supervisor"] = "Reviews"
                st.session_state["sup_review_tab"] = "Evidence and decision"
                st.rerun()


def render_evidence(db, user_id: int) -> None:
    page_header("Evidence Review", "See everything behind a recommendation, then approve, reject or return it.",
                eyebrow="Supervisor")
    pending = decisions.pending_reviews(db, user_id)
    ids = [r["rec_id"] for r in pending]
    if not ids:
        return empty_state("Nothing to review.")
    if st.session_state.get("review_rec") not in ids:
        st.session_state["review_rec"] = ids[0]
    labels = {r["rec_id"]: f"#{r['rec_id']} · {r['kind_label']} · {r['application_id']}" for r in pending}
    rec_id = st.selectbox("Recommendation", ids, format_func=labels.get, key="review_rec")
    p = decisions.review_packet(db, user_id, rec_id)
    rec, file = p["recommendation"], p["file"]
    st.subheader(f"{rec['kind_label']} for {rec['application_id']}")
    human_panel("Case worker's proposal" + (f": {rec['proposed_outcome'].lower()}" if rec["proposed_outcome"] else ""),
                f"{rec['summary']}\n\n{rec['rationale']}", who=rec["author"], when=rec["created_at"].replace("T", " "))
    if rec["ai_call_id"]:
        st.caption("Part of this proposal started as an AI draft that the case worker edited and submitted.")
    c1, c2 = st.columns(2)
    with c1:
        open_issues = [i for i in file["case"]["issues"] if i["status"] in ("OPEN", "AWAITING_VERIFICATION")]
        rule_panel("Open issues (Python monitor)", "; ".join(f"{i['priority']} {i['title']}" for i in open_issues) or "None")
        counts = p["finding_counts"]
        st.markdown("**Document findings by source and review**")
        show_table([{"Source": SOURCE_LABEL[s], **{REVIEW_LABEL[k].split(' by')[0]: v for k, v in c.items()}} for s, c in counts.items()]
                   or [{"Source": "No findings recorded"}])
    with c2:
        st.markdown("**Confirmed findings**")
        confirmed = [f for f in file["findings"] if f["review_status"] == "CONFIRMED"]
        for f in confirmed:
            st.markdown(f"- {SOURCE_LABEL[f['source']]}: {f['message']}")
        if not confirmed:
            st.caption("The case worker has not confirmed any finding.")
        st.markdown("**Notes**")
        for n in file["notes"][:4]:
            st.markdown(f"- {n['body']} *({n['author']})*")
        if p["verified_corrections"]:
            st.markdown("**Messages already sent to the citizen**")
            for c in p["verified_corrections"]:
                st.markdown(f"- {c['final_text']}")
    if p["similar_cases"]:
        with st.expander("Previous resolved cases (database lookup)"):
            show_table([{"Application": c["application_id"], "Issue": c["issue"], "Days": c["days_to_resolve"],
                         "How": c["how_it_was_handled"]} for c in p["similar_cases"]])
    if st.button("Ask AI for a briefing", key="ai_brief"):
        st.session_state["ai_brief_result"] = (rec_id, decisions.ai_briefing(db, user_id, rec_id))
    shown = st.session_state.get("ai_brief_result")
    if shown and shown[0] == rec_id:
        _show_ai(shown[1], "Briefing", db)
    _ai_button("Ask AI to review the evidence (supporting, conflicting, risks)", "ai_evidence",
               lambda: decisions.ai_evidence_review(db, user_id, rec_id), "Evidence review", db, rec_id)
    st.subheader("Your decision")
    st.caption("A written reason is required. Your decision and reason are stored permanently and cannot be edited.")
    with st.form("decision_form"):
        reason = st.text_area("Reason (at least 10 characters)", key="decision_reason", help=REASON_HELP,
                              placeholder="Example: The replacement document resolves the name mismatch and the stage "
                                          "delay is explained, so the escalation is approved.")
        b = st.columns(3)
        pressed = [b[0].form_submit_button("Approve", type="primary"), b[1].form_submit_button("Reject"),
                   b[2].form_submit_button("Return to case worker")]
    for value, hit in zip(("APPROVE", "REJECT", "RETURN"), pressed):
        if hit and _guard(lambda: decisions.decide(db, user_id, rec_id, value, reason)):
            st.session_state.pop("ai_brief_result", None)
            st.rerun()


def render_decision_history(db, user_id: int) -> None:
    page_header("Decision History", "Every decision you and other supervisors have made.", eyebrow="Supervisor")
    done = decisions.decided_reviews(db, user_id)
    if not done:
        return empty_state("No decision has been recorded yet.")
    for d in done:
        human_panel(f"{d['decision'].title()}: {d['kind_label']} for {d['application_id']}",
                    f"{d['reason']}\n\nProposal: {d['summary']}", who=d["decided_by"], when=d["decided_at"])


def render_assign(db, user_id: int) -> None:
    page_header("Assign Cases", "Give an application to a case worker.", eyebrow="Supervisor")
    workers = decisions.case_workers(db, user_id)
    ids = [r[0] for r in db.execute("SELECT application_id FROM applications WHERE application_status IN "
                                    "('SUBMITTED', 'ACTIVE') ORDER BY application_id")]
    with st.form("assign_form"):
        application_id = st.selectbox("Application", ids, key="assign_app")
        worker = st.selectbox("Case worker", workers, format_func=lambda w: clean(w["name"]), key="assign_worker")
        if st.form_submit_button("Assign"):
            if _guard(lambda: decisions.assign_case(db, user_id, application_id, worker["user_id"])):
                st.success("Assigned.")
    rows = db.execute("SELECT c.application_id, u.display_name, c.assigned_at FROM case_assignments c JOIN users u "
                      "ON u.user_id = c.case_worker_id ORDER BY c.assigned_at DESC LIMIT 25").fetchall()
    if rows:
        show_table([{"Application": r[0], "Case worker": r[1], "Assigned": r[2][:16].replace("T", " ")} for r in rows])


# --- System (Supervisor, read-only) -----------------------------------------------------


def render_scheme_config(db, user_id: int) -> None:
    page_header("Scheme Configuration", "Approved scheme rules, read-only. Changing approved criteria needs a new approved version.",
                eyebrow="Supervisor · System")
    cfg = admin_service.scheme_configuration(db, user_id)
    if cfg["valid"]:
        st.success(f"{cfg['file']} is valid · version {cfg['version']}")
    else:
        st.error(f"{cfg['file']} did not validate: {cfg['problem']}")
    for s in cfg["schemes"]:
        with st.expander(f"{s['name']} ({s['id']}) · v{s['version']}"):
            st.markdown("**Eligibility criteria**")
            for c in s["criteria"]:
                st.markdown(f"- {c['summary']} *({c['source'].lower().replace('_', ' ')})*")
            st.markdown("**Required documents:** " + ", ".join(s["documents"]))
            if s["restrictions"]:
                st.markdown("**Restrictions:** " + "; ".join(s["restrictions"]))
    if cfg.get("legacy"):
        st.caption("Hidden legacy scheme(s) kept for existing records: " + ", ".join(cfg["legacy"]))


def render_ai_status(db, user_id: int) -> None:
    page_header("AI and OCR Status", "What is connected, and every AI call that has been recorded.", eyebrow="Supervisor · System")
    s = admin_service.ai_and_ocr_status(db, user_id)
    stat_cards([("AI", "Connected" if s["connected"] else "Not connected"), ("Provider", s["provider"]), ("Model", s["model"]),
                ("OCR engine", "Available" if s["ocr_available"] else "Missing"),
                ("Files uploaded", s["uploads"]), ("Documents analysed", s["analyses"])])
    st.caption(f"API key: {s['key_source']}. The key itself is never displayed. OCR engine: {s['ocr_engine']}.")
    if s["calls_by_task"]:
        show_table([{"Task": r["purpose"].replace("_", " ").title(), "Result": r["status"].replace("_", " ").title(),
                     "Calls": r["calls"]} for r in s["calls_by_task"]])
    else:
        empty_state("No AI call has been recorded.", "Calls appear here once a key is configured and a task is run.")


def _render_document_reviews(db, user_id: int) -> None:
    from src import doc_verification_ui
    doc_verification_ui.render_document_reviews(db, user_id)


CASE_WORKER_NEW = {"My Cases": render_my_cases, "Case Workspace": render_workspace,
                   "Document Reviews": _render_document_reviews}
SUPERVISOR_NEW = {"Pending Reviews": render_reviews, "Evidence Review": render_evidence,
                  "Assign Cases": render_assign, "Decision History": render_decision_history}
SYSTEM_NEW = {"AI and OCR Status": render_ai_status, "Scheme Configuration": render_scheme_config}
