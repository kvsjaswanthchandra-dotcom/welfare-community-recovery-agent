
import streamlit as st
import pandas as pd
import uuid
from datetime import date, timedelta

from src.database import (
    get_supabase_client,
    test_database_connection,
    save_applicant,
    save_application,
    get_applicants,
    get_applications,
)

# --------------------------------------------------
# PAGE CONFIGURATION
# --------------------------------------------------

st.set_page_config(
    page_title="Welfare Community Recovery Assistant",
    page_icon="🤝",
    layout="wide"
)

st.title("🤝 Welfare Community Recovery Assistant")
st.caption("Stalled Application Recovery Assistant")

# --------------------------------------------------
# DATABASE CONNECTION
# --------------------------------------------------

st.sidebar.subheader("Database Connection")

try:
    test_database_connection()
    st.sidebar.success("Supabase connected successfully!")
except Exception as error:
    st.sidebar.error("Database connection failed.")
    st.sidebar.code(str(error))

# --------------------------------------------------
# NAVIGATION
# --------------------------------------------------

st.sidebar.title("Navigation")

page = st.sidebar.radio(
    "Select a section",
    [
        "Dashboard",
        "Application Management",
        "Stalled Applications",
        "Recovery Recommendations",
        "Analytics & Reports"
    ]
)

st.sidebar.divider()

st.sidebar.info(
    "Demonstration application. "
    "Use fictional applicant records only."
)

# --------------------------------------------------
# LOAD DATABASE RECORDS
# --------------------------------------------------

def load_data():
    try:
        applicants_response = get_applicants()
        applications_response = get_applications()

        applicants = applicants_response.data or []
        applications = applications_response.data or []

        return (
            pd.DataFrame(applicants),
            pd.DataFrame(applications),
            None
        )

    except Exception as error:
        return pd.DataFrame(), pd.DataFrame(), str(error)


applicants_df, applications_df, load_error = load_data()

if load_error:
    st.error("Unable to load database records.")
    st.code(load_error)

# --------------------------------------------------
# DASHBOARD
# --------------------------------------------------

if page == "Dashboard":

    st.header("Dashboard Overview")

    total_applicants = len(applicants_df)
    total_applications = len(applications_df)

    if not applications_df.empty:
        stalled_count = 0

        if "last_stage_update_date" in applications_df.columns:
            last_updates = pd.to_datetime(
                applications_df["last_stage_update_date"],
                errors="coerce"
            )

            stalled_count = int(
                (
                    (pd.Timestamp.today() - last_updates).dt.days > 30
                ).sum()
            )
    else:
        stalled_count = 0

    col1, col2, col3 = st.columns(3)

    col1.metric("Total Applicants", total_applicants)
    col2.metric("Total Applications", total_applications)
    col3.metric("Stalled Applications", stalled_count)

    st.divider()

    st.subheader("Recent Applications")

    if not applications_df.empty:
        st.dataframe(
            applications_df.tail(10),
            use_container_width=True
        )
    else:
        st.info("No applications have been registered yet.")

# --------------------------------------------------
# APPLICATION MANAGEMENT
# --------------------------------------------------

elif page == "Application Management":

    st.header("Application Management")

    st.subheader("Register a New Applicant")

    with st.form("applicant_registration_form"):

        col1, col2 = st.columns(2)

        with col1:
            applicant_name = st.text_input("Applicant Name")

            dob = st.date_input(
                "Date of Birth",
                value=date(1995, 1, 1),
                max_value=date.today()
            )

            mobile = st.text_input("Mobile Number")

            district = st.text_input("District")

        with col2:
            livelihood = st.selectbox(
                "Livelihood Sector",
                [
                    "AGRICULTURE",
                    "LIVESTOCK_DAIRY",
                    "ARTISAN_HANDICRAFT",
                    "SMALL_BUSINESS",
                    "STREET_VENDOR",
                    "SELF_EMPLOYED",
                    "SERVICE_WORKER",
                    "HOME_BASED"
                ]
            )

            annual_income = st.number_input(
                "Annual Household Income (₹)",
                min_value=0,
                step=1000
            )

            locality = st.text_input("Locality")

            scheme_id = st.text_input("Scheme ID")

        st.subheader("Application Details")

        col3, col4 = st.columns(2)

        with col3:
            current_stage = st.selectbox(
                "Current Application Stage",
                [
                    "Registration",
                    "Document Verification",
                    "Eligibility Verification",
                    "Bank Verification",
                    "Approval",
                    "Payment"
                ]
            )

            application_date = st.date_input(
                "Application Date",
                value=date.today()
            )

        with col4:
            bank_reference = st.text_input("Bank Reference")

            ifsc_reference = st.text_input("IFSC Reference")

            bank_account_status = st.selectbox(
                "Bank Account Status",
                [
                    "PENDING",
                    "VERIFIED",
                    "FAILED"
                ]
            )

        submitted = st.form_submit_button(
            "Save Applicant and Application",
            use_container_width=True
        )

        if submitted:

            if not applicant_name.strip():
                st.error("Please enter the applicant name.")

            elif not scheme_id.strip():
                st.error("Please enter the Scheme ID.")

            elif not district.strip() or not locality.strip():
                st.error("Please enter the district and locality.")

            elif len(mobile.strip()) != 10 or not mobile.strip().isdigit():
                st.error("Enter a valid 10-digit mobile number.")

            elif dob >= date.today():
                st.error("Date of birth must be before today.")

            else:
                applicant_id = str(uuid.uuid4())
                application_id = str(uuid.uuid4())

                applicant_data = {
                    "applicant_id": applicant_id,
                    "name": applicant_name.strip(),
                    "dob": dob.isoformat(),
                    "livelihood_sector": livelihood,
                    "annual_household_income": annual_income,
                    "mobile": mobile.strip(),
                    "district": district.strip(),
                    "locality": locality.strip()
                }

                application_data = {
                    "application_id": application_id,
                    "applicant_id": applicant_id,
                    "scheme_id": scheme_id.strip(),
                    "application_date": application_date.isoformat(),
                    "current_stage": current_stage,
                    "last_stage_update_date": date.today().isoformat(),
                    "application_status": "ACTIVE",
                    "bank_reference": bank_reference.strip() or None,
                    "ifsc_reference": ifsc_reference.strip() or None,
                    "bank_account_status": bank_account_status
                }

                try:
                    save_applicant(applicant_data)
                    save_application(application_data)

                    st.success(
                        "Applicant and application saved successfully!"
                    )

                    st.rerun()

                except Exception as error:
                    st.error("Unable to save the record.")
                    st.code(str(error))
                    st.warning(
                        "If applicant creation succeeded but application "
                        "creation failed, check the applicants table before "
                        "trying again to avoid duplicate records."
                    )

    st.divider()

    st.subheader("Registered Applicants")

    if not applicants_df.empty:
        st.dataframe(
            applicants_df,
            use_container_width=True
        )
    else:
        st.info("No applicants found in the database.")

# --------------------------------------------------
# STALLED APPLICATIONS
# --------------------------------------------------

elif page == "Stalled Applications":

    st.header("Stalled Applications")

    if applications_df.empty:
        st.info("No applications are available.")

    elif "last_stage_update_date" not in applications_df.columns:
        st.warning("Application update dates are unavailable.")

    else:
        last_updates = pd.to_datetime(
            applications_df["last_stage_update_date"],
            errors="coerce"
        )

        days_stalled = (
            pd.Timestamp.today().normalize() -
            last_updates.dt.normalize()
        ).dt.days

        stalled_df = applications_df[
            days_stalled > 30
        ].copy()

        if not stalled_df.empty:
            st.warning(
                f"{len(stalled_df)} applications have had no update "
                "for more than 30 days."
            )

            st.dataframe(
                stalled_df,
                use_container_width=True
            )
        else:
            st.success("No applications are currently stalled.")

# --------------------------------------------------
# RECOVERY RECOMMENDATIONS
# --------------------------------------------------

elif page == "Recovery Recommendations":

    st.header("Recovery Recommendations")

    if applications_df.empty:
        st.info("Register applications to generate recommendations.")

    else:
        recommendations = []

        for _, application in applications_df.iterrows():

            last_update = pd.to_datetime(
                application.get("last_stage_update_date"),
                errors="coerce"
            )

            if pd.isna(last_update):
                continue

            days = (
                pd.Timestamp.today().normalize() -
                last_update.normalize()
            ).days

            if days > 30:
                stage = application.get(
                    "current_stage",
                    "Unknown"
                )

                if stage == "Document Verification":
                    action = (
                        "Contact the applicant and check missing documents."
                    )

                elif stage == "Bank Verification":
                    action = (
                        "Verify bank details and contact the bank."
                    )

                elif stage == "Eligibility Verification":
                    action = (
                        "Follow up with the eligibility verification officer."
                    )

                else:
                    action = (
                        "Contact the responsible department for an update."
                    )

                recommendations.append({
                    "Application ID": application.get("application_id"),
                    "Current Stage": stage,
                    "Days Without Update": days,
                    "Recommended Action": action
                })

        if recommendations:
            st.dataframe(
                pd.DataFrame(recommendations),
                use_container_width=True
            )
        else:
            st.success(
                "No recovery recommendations are needed right now."
            )

# --------------------------------------------------
# ANALYTICS AND REPORTS
# --------------------------------------------------

elif page == "Analytics & Reports":

    st.header("Analytics & Reports")

    if applications_df.empty:
        st.info("No application data is available for analytics.")

    else:
        st.subheader("Applications by Status")

        if "application_status" in applications_df.columns:
            status_counts = (
                applications_df["application_status"]
                .value_counts()
                .reset_index()
            )

            status_counts.columns = ["Status", "Applications"]

            st.bar_chart(
                status_counts.set_index("Status")
            )

        st.subheader("Applications by Current Stage")

        if "current_stage" in applications_df.columns:
            stage_counts = (
                applications_df["current_stage"]
                .value_counts()
            )

            st.bar_chart(stage_counts)

        st.subheader("Application Records")

        st.dataframe(
            applications_df,
            use_container_width=True
        )

        csv_data = applications_df.to_csv(index=False)

        st.download_button(
            label="Download Applications CSV",
            data=csv_data,
            file_name="applications_report.csv",
            mime="text/csv"
        )

# --------------------------------------------------
# FOOTER
# --------------------------------------------------

st.divider()

st.caption(
    "Welfare Community Recovery Assistant | "
    "Demonstration version"
)


