
import streamlit as st
from supabase import create_client


@st.cache_resource
def get_supabase_client():
    url = st.secrets["SUPABASE_URL"].strip().rstrip("/")
    key = st.secrets["SUPABASE_KEY"].strip()

    return create_client(url, key)


def test_database_connection():
    supabase = get_supabase_client()

    return (
        supabase
        .table("applicants")
        .select("applicant_id")
        .limit(1)
        .execute()
    )


def save_applicant(applicant_data):
    supabase = get_supabase_client()

    return (
        supabase
        .table("applicants")
        .insert(applicant_data)
        .execute()
    )


def save_application(application_data):
    supabase = get_supabase_client()

    return (
        supabase
        .table("applications")
        .insert(application_data)
        .execute()
    )


def get_applicants():
    supabase = get_supabase_client()

    return (
        supabase
        .table("applicants")
        .select("*")
        .execute()
    )


def get_applications():
    supabase = get_supabase_client()

    return (
        supabase
        .table("applications")
        .select("*")
        .execute()
    )
