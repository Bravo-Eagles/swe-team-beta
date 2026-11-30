import streamlit as st
from src.passwords import require_login, logout
from api.auth_api import get_user_role


def sidebar():
    user = require_login()
    role = get_user_role(user["id"])

    st.sidebar.title("CheckIn")

    st.sidebar.page_link("main.py", label="Home")

    if role == "STUDENT":
        st.sidebar.page_link(
            "pages/student_dashboard.py",
            label="Student Dashboard"
        )
        st.sidebar.page_link(
            "pages/check_in.py",
            label="Student Check In"
        )
        st.sidebar.page_link(
            "pages/exit_slip.py",
            label="Exit Slip"
        )
        st.sidebar.page_link(
            "pages/graphs.py",
            label="My Attendance"
        )
    elif role == "TEACHER":
        st.sidebar.page_link(
            "pages/prof_classes.py",
            label="Professor Dashboard"
        )
        st.sidebar.page_link(
            "pages/professor_checkin.py",
            label="Professor Check In"
        )
        st.sidebar.page_link(
            'pages/import.py', 
            label='Import'
        )
        st.sidebar.page_link(
            'pages/data_editor.py', 
            label='Data Editor'
        )
        st.sidebar.page_link(
            "pages/graphs.py",
            label="Attendance Analytics"
        )

    else:
        st.sidebar.warning("Your account has no recognized role.")

    # Global
    st.sidebar.page_link(
        'pages/settings.py', 
        label='Settings'
    )
    st.sidebar.button(
        "Logout",
        on_click=logout,
        type="primary"
    )
