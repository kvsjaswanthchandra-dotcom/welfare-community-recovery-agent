"""Screens for the immediate document scan (citizen) and the document review queue (case worker).

The backend (src/document_verification.py) decides and enforces everything; these functions only
draw it. Python decides the scan outcome, AI text is labelled as a suggestion, and a case worker
makes the final decision.
"""

import io
import json

import streamlit as st

from src import case_service as cases, document_verification as dv
from src.case_service import InvalidInput
from src.citizen_service import AccessDenied
from src.ui import show_table
from src.ui_components import badge, e, empty_state, page_header

PRELIMINARY = ("Automated checks are preliminary. They compare what can be read on the document with your "
               "application. They are not proof that the document is genuine and do not check any government record.")
FIELD_LABELS = {"holder_name": "Name on the document", "lessor_name": "Lessor (land owner)", "survey_number": "Survey number",
                "land_extent_acres": "Land extent (acres)", "issue_date": "Date on the document"}
TONE = {"CHECKS_PASSED": "forest", "ACCEPTED": "forest", "BLOCKED": "terracotta", "REJECTED": "terracotta",
        "REPLACEMENT_REQUESTED": "terracotta", "PENDING_CASE_WORKER_REVIEW": "gold", "SUPERSEDED": "stone"}
DECISION_TEXT = {"ACCEPT": "Accept the document", "REJECT": "Reject the document",
                 "REQUEST_REPLACEMENT": "Ask the citizen for a replacement"}


def _fields_table(fields: dict) -> None:
    rows = [(FIELD_LABELS[k], fields.get(k)) for k in FIELD_LABELS
            if k in fields and (fields.get(k) not in (None, "") or k in ("holder_name", "issue_date"))]
    if not rows:
        return
    st.markdown('<dl class="kv">' + "".join(
        f"<dt>{e(label)}</dt><dd>{e(str(value)) if value not in (None, '') else '<em>Not found on the document</em>'}</dd>"
        for label, value in rows) + "</dl>", unsafe_allow_html=True)


# The citizen-facing verification status of a scan (Python outcome; a case worker decides later).
VERIFICATION_STATUS = {"CHECKS_PASSED": ("Verified", "forest"), "ACCEPTED": ("Verified", "forest"),
                       "BLOCKED": ("Needs attention", "terracotta"),
                       "REPLACEMENT_REQUESTED": ("Needs attention", "terracotta"),
                       "REJECTED": ("Needs attention", "terracotta"),
                       "PENDING_CASE_WORKER_REVIEW": ("Unable to verify", "gold")}
FIELD_RESULT = {"MATCH": ("Match", "forest"), "MISMATCH": ("Mismatch", "terracotta"),
                "PARTIAL": ("Partly matches", "gold"), "UNABLE": ("Unable to verify", "stone")}


def _field_checks(review: dict) -> None:
    """Each compared field: what the application says, what the document says, and the result."""
    checks = (review.get("fields") or {}).get("field_checks") or []
    if not checks:
        return
    rows = []
    for c in checks:
        text, tone = FIELD_RESULT.get(c["result"], (c["result"], "stone"))
        rows.append(f"<tr><td><b>{e(c['field'])}</b></td><td>{e(str(c['on_application'] or '—'))}</td>"
                    f"<td>{e(str(c['on_document'])) if c['on_document'] else '<em>Not read</em>'}</td>"
                    f"<td>{badge(text, tone)}</td></tr>")
    st.markdown('<table class="field-checks" style="width:100%;border-collapse:collapse;font-size:.9rem">'
                "<thead><tr><th align='left'>Field</th><th align='left'>In your application</th>"
                "<th align='left'>On the document</th><th align='left'>Result</th></tr></thead><tbody>"
                + "".join(rows) + "</tbody></table>", unsafe_allow_html=True)


def _ai_explanation(db, review: dict) -> dict | None:
    if not review.get("check_id"):
        return None
    row = db.execute("SELECT ai_status, ai_json FROM citizen_document_checks WHERE check_id = ?", (review["check_id"],)).fetchone()
    if row is None or row["ai_status"] != "OK" or not row["ai_json"]:
        return None
    return json.loads(row["ai_json"])


def citizen_result_card(db, review: dict | None, problem: str | None = None) -> None:
    """The outcome of the scan, in plain words: passed, problem, or waiting for a person."""
    if problem:
        st.error(f"**Document problem: unsupported file.** {problem} The file was not saved. Please choose a PDF, JPG or PNG.")
        return
    if review is None:
        st.caption("Not checked yet. Upload the file again to run the automatic check.")
        return
    status, reasons = review["status"], review["reasons"]
    kind = f" It looks like: **{review['kind_label']}**." if review.get("kind_label") else ""
    label, tone = VERIFICATION_STATUS.get(status, (dv.STATUS_TEXT.get(status, status), "stone"))
    found = review.get("kind_label") or "not identified"
    st.markdown(f"Document uploaded successfully · Document type identified: **{e(found)}** · "
                f"Verification: {badge(label, tone)}", unsafe_allow_html=True)
    _field_checks(review)
    if status in ("CHECKS_PASSED", "ACCEPTED"):
        title = "Checks passed" if status == "CHECKS_PASSED" else "Accepted by a case worker"
        st.success(f"**{title}.**{kind} You can continue.")
    elif status == "BLOCKED":
        st.error(f"**Document problem. Please replace this document before continuing.**{kind}\n\n"
                 + "\n".join(f"- {r['message']}" for r in reasons if r["definite"]))
        others = [r for r in reasons if not r["definite"]]
        if others:
            st.caption("Also noticed: " + " ".join(r["message"] for r in others))
    elif status == "PENDING_CASE_WORKER_REVIEW":
        st.info("**Manual verification required.** The automatic check could not decide, so it did not approve "
                   "or reject this document. A case worker will review it after you submit. You can continue." + kind
                   + "\n\n" + "\n".join(f"- {r['message']}" for r in reasons))
    else:
        st.error(f"**{dv.STATUS_TEXT[status]}.** {review.get('decision_reason') or ''}")
    if review.get("decision_reason") and status in ("ACCEPTED",):
        st.caption(f"Case worker's note: {review['decision_reason']}")
    if review["fields"]:
        with st.expander("What the check read from the document", expanded=status == "CHECKS_PASSED"):
            _fields_table(review["fields"])
    ai = _ai_explanation(db, review)
    if ai:
        with st.expander("AI explanation (suggestion only)"):
            st.write(ai.get("explanation", ""))
            st.caption("Written by an AI assistant from the text above. It can be wrong and decides nothing.")
    st.caption(PRELIMINARY)


def citizen_application_documents(db, user_id: int, application_id: str) -> None:
    """Track Application: each document's review status and the explanation."""
    reviews = dv.citizen_application_reviews(db, user_id, application_id)
    if not reviews:
        return
    st.subheader("Document checks")
    for r in reviews:
        with st.container(border=True):
            st.markdown(f"**{e(r['label'])}** {badge(r['status_text'], TONE.get(r['status'], 'stone'))}",
                        unsafe_allow_html=True)
            st.caption(r["file_name"])
            if r["status"] == "PENDING_CASE_WORKER_REVIEW":
                st.write("A case worker will check this document by hand. Reason: "
                         + " ".join(x["message"] for x in r["reasons"]))
            elif r["decision_reason"]:
                st.write(f"Case worker's explanation: {r['decision_reason']}")
                if r["status"] == "REPLACEMENT_REQUESTED":
                    st.caption("Upload the replacement using the message under “What you need to do”.")


# --- case worker ----------------------------------------------------------------------------------


def _record_download(user_id: int, file_id: int) -> None:
    """Download button callback: write the download to audit_log (the page's connection is closed by now)."""
    from src import dashboard_data, upload_service
    try:
        with dashboard_data.database_session() as callback_db:
            upload_service.record_download(callback_db, user_id, file_id)
    except Exception:  # noqa: BLE001 - logging must never break the page; details go to the server log
        import logging
        logging.getLogger(__name__).exception("Could not record a document download")


def _preview(data: bytes, mime: str) -> None:
    if mime.startswith("image/"):
        st.image(data, width=480)
        return
    try:
        import pypdfium2 as pdfium
        document = pdfium.PdfDocument(data)
        try:
            page = document[0]
            image = page.render(scale=1.4).to_pil()
            page.close()
        finally:
            document.close()
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        st.image(buffer.getvalue(), caption="Page 1 of the original PDF", width=480)
    except Exception:  # noqa: BLE001 - the download below is always available
        st.caption("A preview could not be drawn. Download the original below.")


def render_document_reviews(db, user_id: int) -> None:
    page_header("Document Reviews", "Documents the automatic check could not decide, plus every scanned "
                "document on your cases. You make the final decision, with a reason.", eyebrow="Case Worker")
    show_all = st.toggle("Show documents already decided or passed", key="dr_all")
    items = dv.review_queue(db, user_id, include_decided=show_all)
    if not items:
        return empty_state("No documents are waiting for review.",
                           "Documents appear here after the citizen submits the application.")
    show_table([{"Application": i["application_id"], "Document": i["required_type"].replace("_", " ").title(),
                 "File": i["file_name"], "Status": i["status_text"],
                 "Why": "; ".join(r["code"].replace("_", " ").lower() for r in i["reasons"]) or "—",
                 "Your case": "Yes" if i["assigned_to_me"] else "Not taken yet"} for i in items], height=240)
    labels = {i["review_id"]: f"{i['application_id']} · {i['required_type'].replace('_', ' ').title()} · {i['status_text']}"
              for i in items}
    review_id = st.selectbox("Open a document", list(labels), format_func=labels.get, key="dr_pick")
    picked = next(i for i in items if i["review_id"] == review_id)
    if not picked["assigned_to_me"]:
        # Masked until the case is taken (phase 1): the original and what was read from it stay closed.
        st.info("This document is on a case nobody has taken yet. Take the case to open the original "
                "document and its details.")
        if st.button("Take this case", key=f"dr_take_{review_id}"):
            try:
                cases.claim(db, user_id, picked["application_id"])
                st.rerun()
            except AccessDenied as problem:
                st.error(str(problem))
        return
    try:
        d = dv.review_detail(db, user_id, review_id)
    except AccessDenied as problem:
        return st.error(str(problem))
    st.markdown(f"### {e(d['application_id'])} · {e(d['required_type'].replace('_', ' ').title())} "
                f"{badge(d['status_text'], TONE.get(d['status'], 'stone'))}", unsafe_allow_html=True)
    left, right = st.columns([1, 1], gap="large")
    with left:
        st.markdown("**Original document**")
        _preview(d["data"], d["meta"]["mime"])
        st.download_button("Download the original", d["data"], file_name=d["meta"]["name"], mime=d["meta"]["mime"],
                           key=f"dr_dl_{review_id}", icon=":material/download:",
                           on_click=_record_download, args=(user_id, d["meta"]["file_id"]))
    with right:
        st.markdown("**Why it is here (Python checks)**")
        for r in d["reasons"] or [{"message": "No problems were found automatically.", "definite": False}]:
            st.markdown(f"- {'**Definite:** ' if r['definite'] else ''}{e(r['message'])}", unsafe_allow_html=True)
        if d.get("kind_label"):
            st.caption(f"Detected kind: {d['kind_label']}")
        st.markdown("**Read from the document**")
        _fields_table(d["fields"])
        if d["ocr"]:
            conf = f", confidence {d['ocr']['confidence']:.0%}" if d["ocr"]["confidence"] is not None else ""
            with st.expander(f"Text read by {d['ocr']['method'].replace('_', ' ').lower()}{conf}"):
                st.code(d["ocr"]["text"] or "(no text)", language=None)
        if d["ai"] and d["ai_status"] == "OK":
            with st.expander("AI suggestion (not a decision)"):
                st.write(d["ai"].get("explanation", ""))
                for c in d["ai"].get("comparisons", []):
                    st.caption(f"{c['field']}: {c['assessment'].replace('_', ' ').lower()} — {c.get('note', '')}")
    with st.expander(f"Audit history ({len(d['history'])})"):
        show_table([{"When": h["created_at"].replace("T", " ")[:16], "By": h["display_name"] or "Citizen upload",
                     "Event": h["event_type"].replace("_", " ").title(), "Details": h["details"]} for h in d["history"]])
    if d["status"] not in ("PENDING_CASE_WORKER_REVIEW", "CHECKS_PASSED"):
        st.info(f"Decision recorded: {d['status_text']}. {d['decision_reason'] or ''}")
        return
    if not d["assigned_to_me"]:
        st.info("This application has no case worker yet. Take it to record a decision.")
        if st.button("Take this case", key=f"dr_take_{review_id}", icon=":material/assignment_ind:"):
            try:
                cases.claim(db, user_id, d["application_id"])
            except (AccessDenied, InvalidInput) as problem:
                st.error(str(problem))
            else:
                st.rerun()
        return
    with st.form(f"dr_decide_{review_id}", clear_on_submit=True):
        # No preselected answer: the form clears after every submit (even a refused one), and a
        # default of "Accept" would then be recorded by a second click without the worker choosing it.
        choice = st.radio("Your decision", list(DECISION_TEXT), format_func=DECISION_TEXT.get, horizontal=True,
                          index=None)
        reason = st.text_area("Reason (required, at least 10 characters, shown to the citizen)",
                              placeholder="Example: The name on the land record shows only initials. Please upload a copy "
                                          "that shows your full name.",
                              help="Write what you checked and why, in plain words: the citizen reads this exactly as written.")
        if st.form_submit_button("Record decision", type="primary"):
            try:
                dv.decide_review(db, user_id, review_id, choice, reason)
            except (AccessDenied, InvalidInput) as problem:
                st.error(str(problem))
            else:
                st.session_state["dr_notice"] = "Decision recorded."
                st.rerun()
    notice = st.session_state.pop("dr_notice", None)
    if notice:
        st.success(notice)
