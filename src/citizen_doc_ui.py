"""Citizen screen: scheme-specific documents with Python validation, OCR and AI-assisted analysis.

Draws four separate sections per document (Python validation, OCR extraction, AI-assisted
analysis, final human verification). Files are saved on the citizen's own draft for the
scheme, so everything carries over to New Application. Rules live in citizen_documents.
"""

from datetime import date

import streamlit as st

from src import ai_service, application_service as apps, citizen_documents as cd, upload_service as up
from src.citizen_service import AccessDenied
from src.dashboard_data import demo_date
from src.ui_components import ai_not_run_panel, ai_panel, badge, e, empty_state

STATUS_TONE = {cd.PASS: "forest", cd.WARN: "gold", cd.FAIL: "terracotta", cd.INFO: "stone"}
STATUS_TEXT = {cd.PASS: "Pass", cd.WARN: "Check", cd.FAIL: "Problem", cd.INFO: "Note"}
ACTION_TEXT = {"NO_ACTION_SUGGESTED": "No action suggested", "CONSIDER_REPLACING": "Consider uploading a clearer or different copy",
               "HUMAN_VERIFICATION_RECOMMENDED": "A person should verify this document"}
ASSESS_TEXT = {"APPEARS_TO_MATCH": "Appears to match the expected document", "APPEARS_DIFFERENT": "Appears to be a different kind of document",
               "UNCLEAR": "Unclear whether it matches"}
CMP_TONE = {"CONSISTENT": "forest", "POSSIBLE_MISMATCH": "gold", "NOT_FOUND": "stone", "UNCLEAR": "stone"}


def _draft_for(db, user_id: int, scheme_id: str) -> dict | None:
    return next((apps.get_draft(db, user_id, d["draft_id"]) for d in apps.list_drafts(db, user_id)
                 if d["scheme_id"] == scheme_id), None)


def _python_section(check: dict | None) -> None:
    st.markdown("**1. Python validation** &nbsp; " + badge("Rule check, no AI", "forest"), unsafe_allow_html=True)
    if check is None:
        st.caption("Press Check document to run the validation.")
        return
    for i in check["python"]:
        st.markdown(f"{badge(STATUS_TEXT[i['status']], STATUS_TONE[i['status']])} **{e(i['label'])}** — {e(i['detail'])}",
                    unsafe_allow_html=True)


def _ocr_section(check: dict | None) -> None:
    st.markdown("**2. OCR extraction** &nbsp; " + badge("Machine reading, can be wrong", "stone"), unsafe_allow_html=True)
    if check is None:
        st.caption("Not read yet.")
        return
    o = check["ocr"]
    method = "PDF text layer" if o["method"] == "PDF_TEXT_LAYER" else "image OCR"
    conf = f", average confidence {o['confidence']:.0%}" if o["confidence"] else ""
    st.caption(f"Status: {o['status'].replace('_', ' ').lower()} ({method}{conf}).")
    if o["status"] == "UNAVAILABLE":
        st.warning("No OCR engine is installed, so the text could not be read. A case worker will read the document.")
    elif o["status"] in ("NO_TEXT", "FAILED"):
        st.warning("No text could be read. The document may be blurred, too dark or a scan. "
                   "You can upload a clearer copy, or submit it and a case worker will read it.")
    elif o["confidence"] is not None and o["confidence"] < 0.6:
        st.warning("The text was hard to read. A clearer copy would help.")
    f = check["fields"]
    if o["text"]:
        st.markdown(f"Read from the text: name **{e(f.get('name') or 'not found')}**, date **{e(f.get('issue_date') or 'not found')}**.",
                    unsafe_allow_html=True)
        with st.expander("Text read from the document"):
            st.code(o["text"], language=None)
        st.caption("Long number strings are hidden for your privacy.")


def _ai_section(check: dict | None) -> None:
    st.markdown("**3. AI-assisted analysis** &nbsp; " + badge("Suggestion, needs verification", "ai"), unsafe_allow_html=True)
    if check is None or check["ai_status"] == "NOT_RUN":
        st.caption("Not run. Press Analyse with AI if you want a plain-language second reading.")
        return
    if check["ai_status"] == "NOT_CONNECTED":
        ai_not_run_panel("Document analysis", ai_service.NOT_CONNECTED_TEXT + " " + ai_service.HOW_TO_CONNECT)
        return
    if check["ai_status"] != "OK":
        msg = (check["ai"] or {}).get("message", "") if check["ai"] else ""
        ai_not_run_panel("Document analysis", f"The AI did not give a usable answer ({check['ai_status']}). {msg}")
        return
    a = check["ai"]
    body = (f"{ASSESS_TEXT[a['category_assessment']]}. {a['category_explanation']}\n\n{a['explanation']}\n\n"
            f"Suggestion: {ACTION_TEXT[a['suggested_action']]}.")
    ai_panel("Document analysis (suggestion)", body, model=ai_service.get_model(), call_id=check["ai_call_id"], created=check["created_at"])
    if a["extracted_fields"]:
        st.caption("Fields the AI read: " + "; ".join(f"{x['field']}: {x['value']}" for x in a["extracted_fields"]))
    for c in a["comparisons"]:
        st.markdown(f"{badge(c['assessment'].replace('_', ' ').title(), CMP_TONE[c['assessment']])} **{e(c['field'])}** — "
                    f"declared: {e(c['declared'] or '—')}; found: {e(c['found'] or '—')}. {e(c['note'])}", unsafe_allow_html=True)
    for label, items in (("Missing information", a["missing_information"]), ("Unclear text", a["unclear_text"])):
        if items:
            st.markdown(f"**{label}:** " + "; ".join(e(i) for i in items), unsafe_allow_html=True)
    st.caption("This is an AI suggestion. It cannot confirm that a document is genuine, who owns land, or decide your application.")


def _human_section(human: dict | None) -> None:
    st.markdown("**4. Final human verification**", unsafe_allow_html=True)
    tone = {"VERIFIED": "forest", "REVIEWED": "forest", "REJECTED": "terracotta"}.get((human or {}).get("code"), "gold")
    st.markdown(badge((human or {}).get("code", "NOT_SUBMITTED").replace("_", " ").title(), tone) + " " + e((human or {}).get("text", "")),
                unsafe_allow_html=True)


def _declared_inputs(draft: dict | None, scheme_id: str, rtype: str, rule) -> None:
    doc = ((draft or {}).get("form", {}).get("documents") or {}).get(rtype, {})
    a, b = st.columns(2)
    if rule["name_must_match"]:
        a.text_input("Name printed on the document", doc.get("name_on_document", ""), key=f"ed_n_{scheme_id}_{rtype}")
    try:
        issued = date.fromisoformat(doc.get("issue_date", "")) if doc.get("issue_date") else None
    except ValueError:
        issued = None
    b.date_input("Issue date on the document", issued, min_value=date(1960, 1, 1), max_value=date.fromisoformat(demo_date()),
                 format="DD/MM/YYYY", key=f"ed_d_{scheme_id}_{rtype}")


def _save_declared(db, user_id: int, scheme_id: str, reqs: list[dict]) -> bool:
    draft = _draft_for(db, user_id, scheme_id)
    if draft is None:
        return False
    docs = dict((draft["form"].get("documents") or {}))
    for r in reqs:
        issued = st.session_state.get(f"ed_d_{scheme_id}_{r['type']}")
        docs[r["type"]] = {"name_on_document": st.session_state.get(f"ed_n_{scheme_id}_{r['type']}", "") if r["name_must_match"] else "",
                           "issue_date": issued.isoformat() if issued else ""}
    apps.save_draft(db, user_id, draft["draft_id"], {**draft["form"], "documents": docs})
    return True


def _upload_controls(db, user_id: int, scheme_id: str, rtype: str, has_file: bool) -> None:
    counters = st.session_state.setdefault("citizen_upload_counter", {})
    n = counters.get((scheme_id, rtype), 0)
    chosen = st.file_uploader("Replace file" if has_file else "Choose file (PDF, JPG or PNG, up to 5 MB)",
                              type=["pdf", "jpg", "jpeg", "png"], key=f"eu_{scheme_id}_{rtype}_{n}")
    if chosen is not None and st.button("Save this file", key=f"eu_save_{scheme_id}_{rtype}", icon=":material/upload:"):
        try:
            draft = cd.ensure_draft(db, user_id, scheme_id)
            result = up.save_upload(db, user_id, draft["draft_id"], rtype, chosen.name, chosen.getvalue())
        except up.InvalidUpload as problem:
            st.error(str(problem))
            return
        except apps.OpenApplicationExists as problem:
            st.error(str(problem))
            return
        with st.spinner("Reading the document (the first read can take about ten seconds)…"):
            try:
                cd.check_file(db, user_id, result["file_id"], use_ai=False)
                from src import document_verification
                document_verification.scan(db, user_id, result["file_id"], use_ai=False)
            except AccessDenied as problem:
                st.error(str(problem))
        counters[(scheme_id, rtype)] = n + 1
        st.rerun()


def render_document_panel(db, user_id: int, scheme_id: str) -> None:
    """The whole documents area for one scheme, for the Check Eligibility page."""
    reqs = cd.requirements(scheme_id)
    st.subheader("Documents for this scheme")
    st.caption("Only the documents configured for this scheme are listed. Upload them now to check them early; "
               "they are saved on your draft and reused when you apply. Do not upload documents showing real Aadhaar, "
               "PAN or bank numbers. Checks are suggestions: a case worker verifies every document after you submit.")
    try:
        draft = _draft_for(db, user_id, scheme_id)
    except AccessDenied:
        draft = None
    open_app = apps.open_application_for(db, user_id, scheme_id)
    if open_app:
        st.info(f"You already have application {open_app['application_id']} for this scheme, so documents are managed from Track Application.")
        return
    overview = cd.overview(db, user_id, draft["draft_id"]) if draft else None
    by_type = {d["type"]: d for d in overview["documents"]} if overview else {}
    uploaded = sum(1 for d in by_type.values() if d["uploaded"])
    st.markdown(f"**{uploaded} of {len(reqs)} required documents uploaded.**" +
                ("" if uploaded == len(reqs) else " Missing: " + ", ".join(r["label"] for r in reqs if r["type"] not in by_type or not by_type[r["type"]]["uploaded"]) + "."))
    ai_ready = ai_service.is_connected()
    for r in reqs:
        d = by_type.get(r["type"], {})
        with st.container(border=True, key=f"docbox_{scheme_id}_{r['type']}"):
            st.markdown(f"**{e(r['label'])}** " + (badge("Uploaded", "forest") if d.get("uploaded") else badge("Missing", "gold")), unsafe_allow_html=True)
            if r["guide"]:
                st.caption(r["guide"])
            st.caption(f"Demonstration validity: {r['valid_for_days']} days." if r["valid_for_days"] else "")
            f = d.get("file")
            if f:
                st.markdown(f'<div class="file-card"><strong>{e(f["name"])}</strong> &middot; {f["size_bytes"] / 1024:.0f} KB &middot; '
                            f'uploaded {e(f["uploaded_at"][:10])}</div>', unsafe_allow_html=True)
            _upload_controls(db, user_id, scheme_id, r["type"], bool(f))
            _declared_inputs(draft, scheme_id, r["type"], r)
            if f:
                a, b, c = st.columns(3)
                if a.button("Save progress", key=f"eu_prog_{scheme_id}_{r['type']}", icon=":material/save:", width="stretch"):
                    _save_declared(db, user_id, scheme_id, reqs)
                    st.toast("Progress saved.")
                if b.button("Check document", key=f"eu_chk_{scheme_id}_{r['type']}", icon=":material/fact_check:", width="stretch"):
                    _save_declared(db, user_id, scheme_id, reqs)
                    with st.spinner("Reading the document…"):
                        cd.check_file(db, user_id, f["file_id"], use_ai=False)
                    st.rerun()
                if c.button("Analyse with AI", key=f"eu_ai_{scheme_id}_{r['type']}", icon=":material/auto_awesome:", width="stretch",
                            disabled=not ai_ready, help=None if ai_ready else "AI is not connected."):
                    _save_declared(db, user_id, scheme_id, reqs)
                    with st.spinner("Asking the AI service… the document image and its text are sent for reading."):
                        cd.check_file(db, user_id, f["file_id"], use_ai=True)
                    st.rerun()
                if st.button("Remove file", key=f"eu_rm_{scheme_id}_{r['type']}", icon=":material/delete:"):
                    up.remove_upload(db, user_id, draft["draft_id"], r["type"])
                    st.rerun()
                check = d.get("check")
                _python_section(check)
                _ocr_section(check)
                _ai_section(check)
                _human_section(d.get("human"))
            elif draft is None or not d:
                st.caption("Nothing uploaded yet for this document.")
    if overview and overview["complete"]:
        st.success("All required documents are uploaded. You can continue to New Application.")
