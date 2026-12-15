import streamlit as st
from api.password_reset_api import (
    request_password_reset,
    reset_password
)
from src.style import brand_header, setup_page

setup_page("Reset Password | CheckIn", hide_sidebar=True)

_, center, _ = st.columns([1, 2, 1])

with center:
    brand_header("Reset your password")

    st.write("Enter your email to request a password reset code.")

    email = st.text_input("Email")

    if st.button("Send / Resend reset code"):
        if not email.strip():
            st.error("Please enter your email address.")
        else:
            try:
                request_password_reset(email)
            except Exception:
                pass

            st.info(
                "If your email belongs to a verified account, "
                "a password reset code will be sent."
            )

    with st.form("reset_password_form"):
        code = st.text_input(
            "Verification code",
            max_chars=6
        )

        new_password = st.text_input(
            "New password",
            type="password"
        )

        confirm_password = st.text_input(
            "Confirm new password",
            type="password"
        )

        submitted = st.form_submit_button(
            "Reset password",
            type="primary"
        )

    if submitted:
        if not email.strip():
            st.error("Please enter your email address.")

        elif new_password != confirm_password:
            st.error("Passwords do not match.")

        else:
            success, message = reset_password(
                email, code, new_password
            )

            if success:
                st.success(message)
                st.info("You can now log in with your new password.")
            else:
                st.error(message)

    st.page_link("./pages/login.py", label="Back to login")