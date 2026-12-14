"""The screens of the Citizen Dashboard. Each render_* function draws one page.

Every function gets the open database and the signed-in citizen's user_id. All data and
all access checks are in src/citizen_service.py. Synthetic data only.
"""

from datetime import date

import streamlit as st

from src import citizen_service as svc
from src.dashboard_data import demo_date
from src.models import LivelihoodSector
from src.ui import show_table

DISCLAIMER = "Stages and messages show progress only. They are not an official decision."
STATUS_BADGE = {"OPEN": "🟠 To do", "AWAITING_VERIFICATION": "🟡 Waiting for a check",
                "RESOLVED": "🟢 Fixed", "WAIVED": "⚪ Not needed"}


def go_to(page: str, application_id: str | None = None) -> None:
    """Button action: jump to another citizen page."""
    if application_id:
        st.session_state["citizen_app"] = application_id
    st.session_state["citizen_page"] = page


def pick_application(db, user_id: int, label: str = "Application") -> str | None:
    """A selector that can only offer the citizen's own applications."""
    apps = svc.list_applications(db, user_id)
    if not apps:
        st.info("You have no applications yet. Use **New Application** to start one.")
        return None
    ids = [a["application_id"] for a in apps]
    if st.session_state.get("citizen_app") not in ids:
        st.session_state["citizen_app"] = ids[0]
    return st.selectbox(label, ids, key="citizen_app")


# --- 1. My Dashboard ----------------------------------------------------------------


def render_dashboard(db, user_id: int) -> None:
    summary = svc.get_dashboard(db, user_id)
    st.title("My Dashboard")
    st.caption(f"Welcome, {summary['name']}. {DISCLAIMER}")

    cols = st.columns(3)
    cols[0].metric("My applications", summary["application_count"], border=True)
    cols[1].metric("Things to fix", summary["open_fixes"], border=True)
    cols[2].metric("Approved messages", summary["message_count"], border=True)

    st.subheader("Where my applications are")
    if not summary["applications"]:
        st.info("You have no applications yet. Use **New Application** to start one.")
    for app in summary["applications"]:
        with st.container(border=True):
            left, middle, right = st.columns([3, 3, 2])
            left.markdown(f"**{app['application_id']}** · applied {app['application_date']}")
            middle.markdown(f"Stage: **{app['current_stage']}**  \n"
                            f"Status: {app['application_status'].replace('_', ' ').title()}")
            right.button("Track", key=f"track_{app['application_id']}", on_click=go_to,
                         args=("Track Application", app["application_id"]))
            if app["open_fixes"]:
                st.info(f"{app['open_fixes']} thing(s) to fix on this application.")

    st.subheader("Latest updates")
    if summary["latest_updates"]:
        show_table([{"Date": u["when"], "Application": u["application_id"], "Update": u["event"]
                     + (f" ({u['stage']})" if u["stage"] else ""), "Note": u["note"]}
                    for u in summary["latest_updates"]])
    else:
        st.caption("No updates yet.")


# --- 2. Browse Schemes and Scheme Details --------------------------------------------


def open_scheme(scheme_id: str | None) -> None:
    """Button action: show one scheme's details, or go back to the list (None)."""
    st.session_state["citizen_scheme"] = scheme_id


def _days(value: int | None) -> str:
    return f"{value} days" if value else "No limit set"


def render_browse_schemes(db, user_id: int) -> None:
    schemes = {s["scheme_id"]: s for s in svc.list_schemes()}
    chosen = st.session_state.get("citizen_scheme")
    if chosen in schemes:
        render_scheme_details(chosen)
        return

    st.title("Browse Schemes")
    st.caption("Find a scheme that fits your work, then open it to see what is checked.")
    if not schemes:
        st.info("No schemes are open at the moment.")
        return

    for column, scheme in zip(st.columns(len(schemes), gap="medium"), schemes.values()):
        with column, st.container(border=True):
            st.markdown(f'<span class="scheme-icon">{scheme["icon"]}</span>',
                        unsafe_allow_html=True)
            st.subheader(scheme["name"])
            st.write(scheme["short_purpose"])
            st.markdown(f'<p class="scheme-for"><b>For:</b> {scheme["intended_group"]}</p>',
                        unsafe_allow_html=True)
            st.markdown('<p class="section-label">What is checked</p>', unsafe_allow_html=True)
            st.markdown("\n".join(f"- {c}" for c in scheme["criteria"]))
            st.markdown('<p class="section-label">Documents</p>', unsafe_allow_html=True)
            st.markdown("\n".join(f"- {d}" for d in scheme["documents"]))
            st.button("View details", key=f"scheme_{scheme['scheme_id']}", type="primary",
                      icon=":material/arrow_forward:", on_click=open_scheme,
                      args=(scheme["scheme_id"],), width="stretch")


def render_scheme_details(scheme_id: str) -> None:
    scheme = svc.get_scheme_details(scheme_id)
    st.button("All schemes", icon=":material/arrow_back:", type="tertiary",
              on_click=open_scheme, args=(None,))
    st.title(f'{scheme["icon"]} {scheme["name"]}')
    st.write(scheme["purpose"])

    left, right = st.columns([3, 2], gap="large")
    with left:
        st.subheader("What is checked")
        st.caption("This is a first check only, not a final decision.")
        show_table([{"Question": c["question"], "What is checked": c["criterion"]}
                    for c in scheme["criteria"]])
        st.subheader("Documents you will need")
        show_table([{"Document": d["label"], "Valid for": _days(d["demo_validity_days"]),
                     "Name must match": "Yes" if d["name_must_match"] else "No"}
                    for d in scheme["documents"]])
    with right:
        with st.container(border=True):
            st.markdown("**Who it is for**")
            st.write(scheme["intended_group"])
            st.markdown("**Points to note**")
            st.markdown("\n".join(f"- {a}" for a in scheme["demo_assumptions"]))
        with st.container(border=True):
            st.markdown("**Check if you may qualify**")
            st.button("Check eligibility", type="primary", disabled=True,
                      key="check_eligibility", width="stretch")
            st.caption("Coming soon.")
        with st.expander("Stages of an application"):
            show_table([{"Stage": s["stage"], "Expected time": _days(s["demo_time_limit_days"])}
                        for s in scheme["stages"]])
    st.caption("Not an official government scheme.")


# --- 3. New Application -------------------------------------------------------------


def render_new_application(db, user_id: int) -> None:
    st.title("New Application")
    st.caption("This form is for the AP-CLSS scheme. Forms for the schemes in "
               "**Browse Schemes** are coming soon.")
    st.info("Do not enter an Aadhaar number, bank account number or any ID number. "
            "Only the details of each document are recorded, not the file.")
    profile = svc.get_profile(db, user_id)
    existing = svc.list_applications(db, user_id)
    if existing:
        st.info(f"You already have {len(existing)} application(s). Submit another only if "
                   "you mean to.")

    today = date.fromisoformat(demo_date())
    if "citizen_new_id" in st.session_state:
        st.success(f"Application {st.session_state.pop('citizen_new_id')} was submitted. "
                   "Check **Fix Checklist** to see anything missing.")

    with st.form("new_application"):
        st.subheader("Step 1 · About you")
        st.text_input("Name (from your record)", value=profile["name"], disabled=True)
        mobile = st.text_input("Mobile number (10 digits)", value=profile["mobile"], max_chars=15)
        district = st.text_input("District", value=profile["district"], max_chars=80)
        locality = st.text_input("Locality (optional)", value=profile["locality"], max_chars=80)

        st.subheader("Step 2 · Livelihood and income")
        sector = st.selectbox("Livelihood sector", [s.value for s in LivelihoodSector],
                              format_func=lambda v: v.replace("_", " ").title())
        income = st.number_input("Annual household income (INR)", min_value=0.0, step=1000.0,
                                 value=0.0)

        st.subheader("Step 3 · Document details")
        st.caption("Tick a document only if you have it. Leaving one out is allowed; "
                   "it will appear on your Fix Checklist.")
        documents = []
        for required in svc.RULES["required_documents"]:
            with st.expander(required.replace("_", " ").title(), expanded=True):
                provided = st.checkbox("I have this document", key=f"has_{required}")
                actual = st.selectbox("Type of document you have", svc.PROVIDED_TYPE_CHOICES,
                                      index=svc.PROVIDED_TYPE_CHOICES.index(required),
                                      format_func=lambda v: v.replace("_", " ").title(),
                                      key=f"type_{required}")
                name_on = st.text_input("Name printed on it", value=profile["name"],
                                        max_chars=80, key=f"name_{required}")
                issued = st.date_input("Issue date", value=today, max_value=today,
                                       min_value=date(1950, 1, 1), key=f"date_{required}")
                documents.append({"required_type": required, "provided": provided,
                                  "actual_type": actual, "name_on_document": name_on,
                                  "issue_date": issued})
        submitted = st.form_submit_button("Submit application", type="primary")

    if not submitted:
        return
    form = {"mobile": mobile, "district": district, "locality": locality,
            "livelihood_sector": sector, "annual_household_income": float(income),
            "documents": documents}
    try:
        application_id = svc.submit_application(db, user_id, form)
    except svc.InvalidSubmission as problem:
        st.session_state.pop("citizen_new_id", None)
        st.error("Please correct the following:\n\n" + "\n".join(f"- {e}" for e in problem.errors))
        return
    st.session_state["citizen_new_id"] = application_id
    st.session_state["citizen_app"] = application_id
    st.rerun()


# --- 4. My Applications -------------------------------------------------------------


def render_applications(db, user_id: int) -> None:
    st.title("My Applications")
    apps = svc.list_applications(db, user_id)
    if not apps:
        st.info("You have no applications yet. Use **New Application** to start one.")
        return
    show_table([{"Application": a["application_id"], "Scheme": a["scheme_name"],
                 "Applied on": a["application_date"], "Stage": a["current_stage"],
                 "Status": a["application_status"].replace("_", " ").title(),
                 "To fix": a["open_fixes"]} for a in apps])
    st.caption("Only applications linked to you are shown.")
    for a in apps:
        left, right, _ = st.columns([1, 1, 4])
        left.button(f"Track {a['application_id']}", key=f"t_{a['application_id']}",
                    on_click=go_to, args=("Track Application", a["application_id"]))
        right.button("Fix checklist", key=f"f_{a['application_id']}",
                     on_click=go_to, args=("Fix Checklist", a["application_id"]))


# --- 5. Track Application -----------------------------------------------------------


def render_track(db, user_id: int) -> None:
    st.title("Track Application")
    application_id = pick_application(db, user_id)
    if application_id is None:
        return
    track = svc.track_application(db, user_id, application_id)

    cols = st.columns(3)
    cols[0].metric("Current stage", track["current_stage"].replace("_", " "), border=True)
    cols[1].metric("Status", track["application_status"].replace("_", " ").title(), border=True)
    cols[2].metric("In this stage since", track["stage_entered"] or "—", border=True)
    st.caption(DISCLAIMER)

    st.subheader("Stage history")
    if track["history"]:
        show_table([{"Date": h["when"], "Stage": h["stage"], "What happened": h["event"],
                     "Note": h["note"]} for h in track["history"]])
    else:
        st.info("No stage history is recorded.")

    st.subheader("Detected issues")
    if not track["issues"]:
        st.success("No issues have been detected.")
    for issue in track["issues"]:
        with st.container(border=True):
            st.markdown(f"**{issue['title']}** · {STATUS_BADGE.get(issue['status'], issue['status'])}")
            detail = issue["problem"] or ""
            if issue["citizen_action_needed"] and issue["how_to_fix"]:
                detail += f"  \n**What to do:** {issue['how_to_fix']}"
            if detail:
                st.markdown(detail)
            st.caption(f"Found {issue['detected']}"
                       + (f" · Fixed {issue['resolved']}" if issue["resolved"] else ""))


# --- 6. Fix Checklist ---------------------------------------------------------------


def render_checklist(db, user_id: int) -> None:
    st.title("Fix Checklist")
    application_id = pick_application(db, user_id)
    if application_id is None:
        return
    checklist = svc.get_fix_checklist(db, user_id, application_id)

    if not checklist["to_fix"]:
        st.success("Nothing needs to be fixed on this application right now.")
    else:
        st.info(f"{len(checklist['to_fix'])} thing(s) need your attention.")
    for item in checklist["to_fix"]:
        with st.container(border=True):
            st.markdown(f"☐ **{item['title']}**" + (f" · {item['item']}" if item["item"] else ""))
            st.markdown(item["problem"])
            st.markdown(f"**What to do:** {item['how_to_fix']}")
            st.caption(f"Found {item['detected']} · {STATUS_BADGE.get(item['status'], item['status'])}")

    if checklist["fixed"]:
        with st.expander(f"Already fixed ({len(checklist['fixed'])})"):
            for item in checklist["fixed"]:
                st.markdown(f"☑ {item['title']}"
                            + (f" · {item['item']}" if item["item"] else "")
                            + f" — fixed {item['resolved']}")
    st.caption("Bank details are only ever asked for by a case worker. "
               "Never type a bank account or ID number here.")


# --- 7. My Messages -----------------------------------------------------------------


def render_messages(db, user_id: int) -> None:
    st.title("My Messages")
    st.caption("Only messages that a case worker has approved are shown here.")
    messages = svc.list_messages(db, user_id)
    if not messages:
        st.info("You have no approved messages yet.")
        return
    for m in messages:
        with st.container(border=True):
            st.markdown(f"**{m['about']}** · {m['application_id']}")
            st.write(m["message"])
            st.caption(f"Approved {m['approved_on']}")


PAGES = {
    "My Dashboard": render_dashboard,
    "Browse Schemes": render_browse_schemes,
    "My Applications": render_applications,
    "New Application": render_new_application,
    "Track Application": render_track,
    "Fix Checklist": render_checklist,
    "My Messages": render_messages,
}
