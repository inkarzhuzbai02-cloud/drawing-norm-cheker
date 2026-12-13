import streamlit as st
from auth import get_supabase


def _db():
    sb = get_supabase()
    # Без этой строки запросы идут как «анонимные», и RLS их отклонит
    sb.postgrest.auth(st.session_state["access_token"])
    return sb


def _uid():
    return st.session_state.get("user_id")


def load_user_data():
    """Загружает данные пользователя один раз за сессию (после входа)."""
    if st.session_state.get("data_loaded") or not _uid():
        return

    db = _db()
    uid = _uid()

    projects = (
        db.table("projects").select("*").eq("user_id", uid)
        .order("created_at").execute().data
    )
    reports = (
        db.table("reports").select("*").eq("user_id", uid)
        .order("created_at").execute().data
    )
    chats = (
        db.table("chats").select("*").eq("user_id", uid)
        .order("created_at").execute().data
    )
    state = (
        db.table("user_state").select("*").eq("user_id", uid)
        .execute().data
    )

    st.session_state.projects = [
        {
            "id": p["id"],
            "name": p["name"],
            "type": p["type"],
            "budget": float(p["budget"] or 0),
        }
        for p in projects
    ]
    st.session_state.total_budget = sum(
        p["budget"] for p in st.session_state.projects
    )
    st.session_state.reports = [r["data"] for r in reports]
    st.session_state.chat = [
        {"role": c["role"], "content": c["content"]} for c in chats
    ]

    if state:
        st.session_state.page = state[0].get("page") or "dashboard"
        st.session_state.language = state[0].get("language") or "ru"

    st.session_state.data_loaded = True


def save_project(project):
    row = (
        _db().table("projects")
        .insert({
            "user_id": _uid(),
            "name": project["name"],
            "type": project["type"],
            "budget": project["budget"],
        })
        .execute().data[0]
    )
    project["id"] = row["id"]


def delete_project(project_id):
    _db().table("projects").delete().eq("id", project_id).execute()


def save_report(report):
    _db().table("reports").insert({
        "user_id": _uid(),
        "data": report,
    }).execute()


def save_chat_message(message):
    _db().table("chats").insert({
        "user_id": _uid(),
        "role": message["role"],
        "content": message["content"],
    }).execute()


def clear_chat():
    _db().table("chats").delete().eq("user_id", _uid()).execute()


def save_state(**fields):
    """Например: save_state(page="projects") или save_state(language="en")."""
    _db().table("user_state").upsert({
        "user_id": _uid(),
        **fields,
    }).execute()
