
import streamlit as st
from supabase import Client, create_client


@st.cache_resource
def get_supabase_client() -> Client:
    """Create and cache the Supabase database connection."""

    supabase_url = st.secrets["SUPABASE_URL"]
    supabase_key = st.secrets["SUPABASE_KEY"]

    return create_client(supabase_url, supabase_key)


def test_database_connection():
    """Check whether the database is reachable."""

    supabase = get_supabase_client()

    response = (
        supabase
        .table("applicants")
        .select("applicant_id")
        .limit(1)
        .execute()
    )

    return response
