import streamlit as st

from api.verification_api import (
    is_email_verified,
    request_verification_code,
    verify_email,
)
from src.passwords import current_user, logout
from src.style import brand_header, setup_page

setup_page("Verify Email | CheckIn", hide_sidebar=True)
# Complete logout if it is already in progress.
if st.session_state.get("logging_out"):
    logout()
user = current_user()

if user is None:
    st.switch_page("./pages/login.py")

account_id = user["id"]

_, center, _ = st.columns([1, 2, 1])

with center:
    brand_header("Verify your email")

    # Allow users to log out before verifying their email.
    if st.button("Log out"):
        logout()
    if is_email_verified(account_id):
        st.success("Your email is verified.")

        if st.button("Continue", type="primary"):
            if st.session_state.get("pending_join_code"):
                st.switch_page("./pages/join.py")
            else:
                st.switch_page("./pages/login.py")

        st.stop()

    st.write(f"Verify ownership of **{user['email']}**.")
    st.info("Request a verification code and check your email.")

    if st.button("Send / Resend verification code"):
        try:
            request_verification_code(account_id)
        except ValueError as e:
            st.error(str(e))
        except Exception:
            st.error(
                "Unable to send verification email. "
                "Please try again later."
            )
        else:
            st.success("Verification code sent.")

    with st.form("verification_form"):
        code = st.text_input(
            "Verification code",
            max_chars=6,
            placeholder="Enter six-digit code",
        )

        submitted = st.form_submit_button(
            "Verify email", type="primary"
        )

    if submitted:
        success, message = verify_email(account_id, code)

        if success:
            st.rerun()
        else:
            st.error(message)