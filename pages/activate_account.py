import streamlit as st

from api.activation_api import activate_account
from src.style import setup_page, brand_header

setup_page()

token = st.query_params.get("token", "")

brand_header("ACTIVATE YOUR ACCOUNT")

if not token:
    st.error("Invalid activation link.")
    st.stop()

st.write("Create a password to activate your student account.")

with st.form("activation_form"):
    password = st.text_input(
        "Create password",
        type="password"
    )

    confirm_password = st.text_input(
        "Confirm password",
        type="password"
    )

    submitted = st.form_submit_button("Activate Account")

if submitted:
    if password != confirm_password:
        st.error("Passwords do not match.")
    else:
        success, message = activate_account(token, password)

        if success:
            st.query_params.clear()
            st.success(message)
            st.info("You can now log in using your new password.")
        else:
            st.error(message)

st.page_link("pages/login.py", label="Back to login")