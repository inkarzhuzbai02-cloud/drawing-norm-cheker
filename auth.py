
import streamlit as st
from supabase import create_client


def get_supabase():
    return create_client(
        st.secrets["SUPABASE_URL"],
        st.secrets["SUPABASE_KEY"]
    )


def register_user(email, password):
    supabase = get_supabase()

    return supabase.auth.sign_up({
        "email": email,
        "password": password
    })


def login_user(email, password):
    supabase = get_supabase()

    response = supabase.auth.sign_in_with_password({
        "email": email,
        "password": password
    })

    session = response.session
    user = response.user

    st.session_state["access_token"] = session.access_token
    st.session_state["refresh_token"] = session.refresh_token
    st.session_state["user_id"] = user.id
    st.session_state["user_email"] = user.email

    return user


def logout_user():
    st.session_state.clear()
    st.rerun()


def is_authenticated():
    token = st.session_state.get("access_token")
    refresh = st.session_state.get("refresh_token")

    if not token or not refresh:
        return False

    try:
        supabase = get_supabase()
        response = supabase.auth.set_session(token, refresh)

        st.session_state["access_token"] = response.session.access_token
        st.session_state["refresh_token"] = response.session.refresh_token
        st.session_state["user_id"] = response.user.id
        st.session_state["user_email"] = response.user.email

        return True

    except Exception:
        st.session_state.pop("access_token", None)
        st.session_state.pop("refresh_token", None)
        st.session_state.pop("user_id", None)
        st.session_state.pop("user_email", None)
        return False
