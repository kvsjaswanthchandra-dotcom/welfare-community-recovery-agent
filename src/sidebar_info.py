"""Sidebar panels: the citizen's own profile, and the applicant a staff member is looking at.

Staff see the same limited details as the dashboards (shortened name, masked mobile).
"""

import streamlit as st

from src import case_service
from src import dashboard_data as data
from src import profile_service as ps
from src.ui_components import e


def _row(label: str, value) -> str:
    return (f'<div style="display:flex;justify-content:space-between;gap:.6rem;font-size:.85rem">'
            f'<span style="opacity:.7">{e(label)}</span><strong style="text-align:right">'
            f'{e(str(value) if value not in (None, "") else "Not set")}</strong></div>')


def citizen_profile(db, user_id: int) -> None:
    """Own profile summary for the bottom of the citizen's sidebar. Own data only."""
    p = ps.get_profile(db, user_id)
    done = ps.completion(p)
    citizen_id = db.execute("SELECT citizen_id FROM user_credentials WHERE user_id = ?", (user_id,)).fetchone()
    st.markdown("**My profile**")
    st.markdown(_row("Name", p["full_name"]) + _row("Citizen ID", citizen_id["citizen_id"] if citizen_id else None)
                + _row("District", p["district"]) + _row("Occupation", p["occupation"]), unsafe_allow_html=True)
    st.progress(done["percent"] / 100, text=f"Profile {done['percent']}% complete")


def staff_applicant(db, role: str, user_id: int, page: str | None = None) -> None:
    """The applicant of the case in focus: the case worker's chosen case, or the supervisor's review."""
    application_id = None
    if role == "CASE_WORKER":
        if page == "Case Workspace":
            application_id = st.session_state.get("cw_case")
        elif page == "Case Details":
            application_id = st.session_state.get("case_id")
        else:
            application_id = st.session_state.get("cw_case") or st.session_state.get("case_id")
    elif role == "SUPERVISOR" and page == "Applications" and st.session_state.get("sup_open_app"):
        application_id = st.session_state["sup_open_app"]
    elif role == "SUPERVISOR":
        rec = st.session_state.get("review_rec")
        row = db.execute("SELECT application_id FROM recommendations WHERE rec_id = ?", (rec,)).fetchone() if rec else None
        application_id = row["application_id"] if row else None
    st.markdown("**Applicant in focus**")
    if not application_id:
        st.caption("Open a case to see the applicant here.")
        return
    from src import authz
    if role == "CASE_WORKER" and not authz.can_open_case_file(db, user_id, application_id):
        # Unassigned or someone else's case: no contact details in the sidebar (phase 1).
        st.caption("Take this case to see the applicant's details.")
        return
    try:
        if role == "CASE_WORKER" and page == "Case Workspace":
            a = case_service.case_file(db, user_id, application_id)["case"]["application"]
        else:
            a = data.get_case(db, application_id, user_id)["application"]
    except Exception:  # noqa: BLE001 - a stale or unauthorized selection must not break the page
        st.caption("Open a case to see the applicant here.")
        return
    st.markdown(_row("Application", a["application_id"]) + _row("Applicant", a["applicant"])
                + _row("Mobile", a["mobile"]) + _row("District", a["district"])
                + _row("Scheme", a["scheme_id"]) + _row("Stage", a["current_stage"])
                + _row("Status", a["application_status"].title()), unsafe_allow_html=True)
