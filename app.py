
import streamlit as st
import pandas as pd
from datetime import date, timedelta

from src.models import Application, ApplicationStatus, LivelihoodSector
from src.database import test_database_connection


# --------------------------------------------------
# PAGE CONFIGURATION
# --------------------------------------------------

st.set_page_config(
    page_title="Welfare Recovery Assistant",
    page_icon="🏛️",
    layout="wide"
)

st.title("🏛️ Welfare Community Recovery Assistant")
st.caption(
    "Welfare application monitoring | Synthetic demonstration data only"
)

STALLED_DAYS = 30


# --------------------------------------------------
# SUPABASE CONNECTION TEST
# --------------------------------------------------

st.sidebar.subheader("Database Connection")

try:
    test_database_connection()
    st.sidebar.success("Supabase connected successfully!")
except Exception as error:
    st.sidebar.error("Database connection failed.")
    st.sidebar.caption(str(error))


# --------------------------------------------------
# SAMPLE DATA
# --------------------------------------------------

def create_demo_applications():

    today = date.today()

    sample_records = [
        ("APP001", "DEMO001", "Demo Applicant 1",
         LivelihoodSector.AGRICULTURE, 120000,
         "Andhra Pradesh", "Document Verification", 45,
         ApplicationStatus.ACTIVE, "BANK_PENDING"),

        ("APP002", "DEMO002", "Demo Applicant 2",
         LivelihoodSector.SMALL_BUSINESS, 180000,
         "Telangana", "Bank Verification", 60,
         ApplicationStatus.ACTIVE, "PENDING"),

        ("APP003", "DEMO003", "Demo Applicant 3",
         LivelihoodSector.LIVESTOCK_DAIRY, 95000,
         "Karnataka", "Application Review", 10,
         ApplicationStatus.SUBMITTED, "VERIFIED"),

        ("APP004", "DEMO004", "Demo Applicant 4",
         LivelihoodSector.STREET_VENDOR, 85000,
         "Andhra Pradesh", "Final Approval", 5,
         ApplicationStatus.ACTIVE, "VERIFIED"),

        ("APP005", "DEMO005", "Demo Applicant 5",
         LivelihoodSector.ARTISAN_HANDICRAFT, 110000,
         "Tamil Nadu", "Document Verification", 75,
         ApplicationStatus.ACTIVE, "DOCUMENT_REQUIRED"),

        ("APP006", "DEMO006", "Demo Applicant 6",
         LivelihoodSector.SELF_EMPLOYED, 150000,
         "Kerala", "Application Review", 15,
         ApplicationStatus.CLOSED, "VERIFIED"),

        ("APP007", "DEMO007", "Demo Applicant 7",
         LivelihoodSector.HOME_BASED, 90000,
         "Andhra Pradesh", "Bank Verification", 50,
         ApplicationStatus.ACTIVE, "BANK_PENDING"),

        ("APP008", "DEMO008", "Demo Applicant 8",
         LivelihoodSector.SERVICE_WORKER, 200000,
         "Telangana", "Application Review", 3,
         ApplicationStatus.SUBMITTED, "VERIFIED"),
    ]

    applications = []

    for record in sample_records:

        (
            app_id, applicant_id, name, sector,
            income, district, stage, days, status,
            bank_status
        ) = record

        application = Application(
            application_id=app_id,
            applicant_id=applicant_id,
            name=name,
            date_of_birth=date(1990, 1, 1),
            livelihood_sector=sector,
            annual_household_income=income,
            mobile="9000000000",
            district=district,
            application_date=today - timedelta(days=days + 20),
            current_stage=stage,
            last_stage_update_date=today - timedelta(days=days),
            application_status=status,
            scheme_id="DEMO-SCHEME-001",
            bank_reference=None,
            ifsc_reference=None,
            bank_account_status=bank_status
        )

        applications.append(application)

    return applications


if "applications" not in st.session_state:
    st.session_state.applications = create_demo_applications()


# --------------------------------------------------
# DATA PROCESSING
# --------------------------------------------------

def get_application_data():

    rows = []

    for app in st.session_state.applications:

        days_pending = (
            date.today() - app.last_stage_update_date
        ).days

        is_stalled = (
            app.application_status in [
                ApplicationStatus.SUBMITTED,
                ApplicationStatus.ACTIVE
            ]
            and days_pending >= STALLED_DAYS
        )

        rows.append({
            "Application ID": app.application_id,
            "Applicant": app.name,
            "Sector": app.livelihood_sector.value,
            "District": app.district,
            "Income": app.annual_household_income,
            "Stage": app.current_stage,
            "Status": app.application_status.value,
            "Last Updated": str(app.last_stage_update_date),
            "Days Pending": days_pending,
            "Stalled": "Yes" if is_stalled else "No",
            "Bank Status": app.bank_account_status or "Unknown"
        })

    return pd.DataFrame(rows)


# --------------------------------------------------
# RECOVERY RECOMMENDATIONS
# --------------------------------------------------

def recovery_recommendation(app):

    days = (
        date.today() - app.last_stage_update_date
    ).days

    if days < STALLED_DAYS:
        return "Continue routine monitoring"

    if app.bank_account_status == "BANK_PENDING":
        return "Verify bank account details"

    if app.bank_account_status == "DOCUMENT_REQUIRED":
        return "Request missing documents"

    if app.current_stage == "Document Verification":
        return "Review pending documents"

    if app.current_stage == "Bank Verification":
        return "Contact bank verification team"

    if app.current_stage == "Application Review":
        return "Escalate application for review"

    return "Refer to the responsible welfare officer"


# --------------------------------------------------
# SIDEBAR NAVIGATION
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
    "All applicant records are synthetic."
)


# --------------------------------------------------
# PREPARE DATA
# --------------------------------------------------

df = get_application_data()


# --------------------------------------------------
# 1. DASHBOARD
# --------------------------------------------------

if page == "Dashboard":

    st.header("📊 Dashboard Overview")

    total = len(df)

    active = sum(
        app.application_status == ApplicationStatus.ACTIVE
        for app in st.session_state.applications
    )

    submitted = sum(
        app.application_status == ApplicationStatus.SUBMITTED
        for app in st.session_state.applications
    )

    stalled = (df["Stalled"] == "Yes").sum()

    c1, c2, c3, c4 = st.columns(4)

    c1.metric("Total Applications", total)
    c2.metric("Active Applications", active)
    c3.metric("Submitted Applications", submitted)
    c4.metric("Stalled Applications", stalled)

    st.divider()

    left, right = st.columns(2)

    with left:
        st.subheader("Application Status")
        st.bar_chart(df["Status"].value_counts())

    with right:
        st.subheader("Applications by Livelihood Sector")
        st.bar_chart(df["Sector"].value_counts())

    st.subheader("Recent Applications")

    st.dataframe(
        df,
        use_container_width=True,
        hide_index=True
    )


# --------------------------------------------------
# 2. APPLICATION MANAGEMENT
# --------------------------------------------------

elif page == "Application Management":

    st.header("📝 Welfare Application Management")

    with st.form("new_application_form"):

        st.subheader("Register a New Application")

        col1, col2 = st.columns(2)

        with col1:

            name = st.text_input("Applicant Name")

            applicant_id = st.text_input("Applicant ID")

            mobile = st.text_input("Mobile Number")

            dob = st.date_input(
                "Date of Birth",
                value=date(1990, 1, 1),
                max_value=date.today()
            )

            district = st.text_input("District")

            locality = st.text_input("Locality (Optional)")

        with col2:

            sector = st.selectbox(
                "Livelihood Sector",
                list(LivelihoodSector),
                format_func=lambda x: x.value
            )

            income = st.number_input(
                "Annual Household Income (₹)",
                min_value=0.0,
                value=100000.0
            )

            scheme_id = st.text_input(
                "Scheme ID",
                value="DEMO-SCHEME-001"
            )

            stage = st.selectbox(
                "Current Stage",
                [
                    "Application Review",
                    "Document Verification",
                    "Bank Verification",
                    "Final Approval"
                ]
            )

        submitted = st.form_submit_button(
            "Register Application",
            use_container_width=True
        )

        if submitted:

            if not name.strip() or not applicant_id.strip():
                st.error("Please enter the applicant name and ID.")

            elif not mobile.strip():
                st.error("Please enter a mobile number.")

            elif (
                len(mobile.strip()) != 10
                or not mobile.strip().isdigit()
            ):
                st.error("Enter a valid 10-digit mobile number.")

            elif dob >= date.today():
                st.error("Date of birth must be in the past.")

            elif not district.strip():
                st.error("Please enter a district.")

            elif any(
                a.applicant_id == applicant_id.strip()
                for a in st.session_state.applications
            ):
                st.error("This applicant ID already exists.")

            else:

                new_id = (
                    f"APP{len(st.session_state.applications) + 1:03d}"
                )

                new_app = Application(
                    application_id=new_id,
                    applicant_id=applicant_id.strip(),
                    name=name.strip(),
                    date_of_birth=dob,
                    livelihood_sector=sector,
                    annual_household_income=income,
                    mobile=mobile.strip(),
                    district=district.strip(),
                    locality=locality.strip() or None,
                    application_date=date.today(),
                    current_stage=stage,
                    last_stage_update_date=date.today(),
                    application_status=ApplicationStatus.SUBMITTED,
                    scheme_id=scheme_id.strip() or "DEMO-SCHEME-001",
                    bank_account_status="PENDING"
                )

                st.session_state.applications.append(new_app)

                st.success(
                    f"Application {new_id} registered successfully!"
                )

                st.rerun()

    st.divider()

    st.subheader("All Registered Applications")

    st.dataframe(
        get_application_data(),
        use_container_width=True,
        hide_index=True
    )


# --------------------------------------------------
# 3. STALLED APPLICATIONS
# --------------------------------------------------

elif page == "Stalled Applications":

    st.header("🚨 Stalled Application Monitoring")

    st.write(
        f"Applications not updated for {STALLED_DAYS} days or more."
    )

    stalled_df = df[df["Stalled"] == "Yes"]

    st.metric("Stalled Applications", len(stalled_df))

    if stalled_df.empty:

        st.success("No stalled applications found.")

    else:

        st.dataframe(
            stalled_df,
            use_container_width=True,
            hide_index=True
        )

        st.warning(
            "These applications may require follow-up "
            "by the responsible officer."
        )


# --------------------------------------------------
# 4. RECOVERY RECOMMENDATIONS
# --------------------------------------------------

elif page == "Recovery Recommendations":

    st.header("🤖 Recovery Recommendations")

    st.caption(
        "Rule-based demonstration recommendations, "
        "not AI-generated decisions."
    )

    for app in st.session_state.applications:

        days = (
            date.today() - app.last_stage_update_date
        ).days

        if (
            days >= STALLED_DAYS
            and app.application_status in [
                ApplicationStatus.SUBMITTED,
                ApplicationStatus.ACTIVE
            ]
        ):

            with st.container(border=True):

                st.subheader(
                    f"{app.application_id} - {app.name}"
                )

                st.write(f"**Current Stage:** {app.current_stage}")

                st.write(f"**District:** {app.district}")

                st.write(f"**Days Without Update:** {days}")

                recommendation = recovery_recommendation(app)

                st.info(
                    f"Suggested Action: {recommendation}"
                )

                st.caption(
                    "This is a suggested administrative follow-up, "
                    "not an automatic approval or rejection."
                )


# --------------------------------------------------
# 5. ANALYTICS AND REPORTS
# --------------------------------------------------

elif page == "Analytics & Reports":

    st.header("📈 Analytics & Reports")

    st.subheader("Application Status Distribution")

    st.bar_chart(df["Status"].value_counts())

    st.subheader("District-wise Applications")

    st.bar_chart(df["District"].value_counts())

    st.subheader("Income Distribution")

    st.bar_chart(
        df.set_index("Application ID")["Income"]
    )

    st.subheader("Application Report")

    st.dataframe(
        df,
        use_container_width=True,
        hide_index=True
    )

    csv = df.to_csv(index=False).encode("utf-8")

    st.download_button(
        label="📥 Download Application Report (CSV)",
        data=csv,
        file_name="welfare_application_report.csv",
        mime="text/csv"
    )


# --------------------------------------------------
# FOOTER
# --------------------------------------------------

st.divider()

st.caption(
    "Welfare Community Recovery Assistant | "
    "Synthetic demonstration data only | "
    "Recovery recommendations require human review."
)

