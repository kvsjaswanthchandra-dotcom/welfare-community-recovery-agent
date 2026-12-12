"""Sidebar panels: the citizen's own profile, and the applicant a staff member is looking at.

Staff see the same limited details as the dashboards (shortened name, masked mobile).
"""

import streamlit as st

from src import dashboard_data as data
from src import profile_service as ps
from src.ui_components import e


def _row(label: str, value) -> str:
    return (f'<div style="display:flex;justify-content:space-between;gap:.6rem;font-size:.85rem">'
            f'<span style="opacity:.7">{e(label)}</span><strong style="text-align:right">'
            f'{e(str(value) if value not in (None, "") else "Not set")}</strong></div>')


def citizen_profile(db, user_id: int) -> None:
    """Own profile summary for the citizen's sidebar. Own data only."""
    p = ps.get_profile(db, user_id)
    done = ps.completion(p)
    citizen_id = db.execute("SELECT citizen_id FROM user_credentials WHERE user_id = ?", (user_id,)).fetchone()
    st.markdown("**My profile**")
    st.markdown(_row("Name", p["full_name"]) + _row("Citizen ID", citizen_id["citizen_id"] if citizen_id else None)
                + _row("Mobile", p["mobile"]) + _row("District", p["district"])
                + _row("Occupation", p["occupation"]) + _row("Income band", ps.band_label(p["income_band"]) if p["income_band"] else None)
                + _row("Household", p["household_size"]), unsafe_allow_html=True)
    st.progress(done["percent"] / 100, text=f"Profile {done['percent']}% complete")
    st.button("Edit profile", key="sidebar_edit_profile", icon=":material/person:", width="stretch",
              on_click=lambda: st.session_state.update(citizen_page="My Profile"))


def staff_applicant(db, role: str) -> None:
    """The applicant of the case in focus: the case worker's chosen case, or the supervisor's review."""
    application_id = None
    if role == "CASE_WORKER":
        application_id = st.session_state.get("cw_case") or st.session_state.get("case_id")
    elif role == "SUPERVISOR":
        rec = st.session_state.get("review_rec")
        row = db.execute("SELECT application_id FROM recommendations WHERE rec_id = ?", (rec,)).fetchone() if rec else None
        application_id = row["application_id"] if row else None
    st.markdown("**Applicant in focus**")
    if not application_id:
        st.caption("Open a case to see the applicant here.")
        return
    try:
        a = data.get_case(db, application_id)["application"]
    except Exception:  # noqa: BLE001 - a stale selection must not break the page
        st.caption("Open a case to see the applicant here.")
        return
    st.markdown(_row("Application", a["application_id"]) + _row("Applicant", a["applicant"])
                + _row("Mobile", a["mobile"]) + _row("District", a["district"])
                + _row("Scheme", a["scheme_id"]) + _row("Stage", a["current_stage"])
                + _row("Status", a["application_status"].title()), unsafe_allow_html=True)
