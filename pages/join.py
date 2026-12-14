"""Join a class with the professor's invite link: /join?code=..."""

import streamlit as st

from api.auth_api import get_user_role
from api.verification_api import is_email_verified
from api.roster_api import find_join_class, has_student_record, join_class
from src.passwords import current_user
from src.style import brand_header, setup_page

setup_page("Join a class | CheckIn", hide_sidebar=True)

# Remember the code while the student signs up or logs in (like an NFC tap),
# and take it out of the address bar.
code = st.query_params.get("code")
if code:
    st.session_state["pending_join_code"] = code
    st.query_params.clear()
code = st.session_state.get("pending_join_code")
found = find_join_class(code)

_, center, _ = st.columns([1, 2, 1])
with center:
    brand_header("Join a class")

    if found is None:
        st.session_state.pop("pending_join_code", None)
        st.error(
            "This invite link isn't valid or has been turned off. "
            "Ask your professor for a new one."
        )
        st.stop()

    st.info(
        f"You're joining **{found['name']} ({found['course_id']})**, "
        f"{found['semester']} {found['year']}."
    )

    user = current_user()
    if user is None:
        st.write("Create an account, or log in if you already have one.")
        if st.button("Sign up", type="primary"):
            st.switch_page("./pages/signup.py")
        if st.button("Log in"):
            st.switch_page("./pages/login.py")
        st.stop()

    if get_user_role(user["id"]) != "STUDENT":
        st.warning("Only student accounts can join a class with an invite link.")
        st.stop()
    if not is_email_verified(user["id"]):
            st.warning("You must verify your email before joining this class.")

            if st.button("Verify my email", type="primary"):
                st.switch_page("./pages/verify_email.py")

            st.stop()
    # A student record holds the name; ask for it only if there isn't one yet.
    needs_name = not has_student_record(user["id"])
    with st.form("join_form", border=False):
        first_name = st.text_input("First name") if needs_name else None
        last_name = st.text_input("Last name") if needs_name else None
        joined = st.form_submit_button("Join class", type="primary")

    if joined:
        try:
            join_class(user["id"], code, first_name, last_name)
        except ValueError as e:
            st.error(str(e))
        else:
            st.session_state.pop("pending_join_code", None)
            st.success("You're in! You can check in to this class now.")
            st.page_link("main.py", label="Go to the home page")