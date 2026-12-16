# import streamlit
# from src.passwords import signup_user_account

# streamlit.set_page_config(initial_sidebar_state="collapsed")

# # Hide the sidebar and its collapse/expand control entirely
# streamlit.markdown(
#     """
#     <style>
#         [data-testid="stSidebar"],
#         [data-testid="stSidebarCollapsedControl"] {
#             display: none;
#         }
#     </style>
#     """,
#     unsafe_allow_html=True,
# )

# # Center the card using empty columns on either side
# _, center, _ = streamlit.columns([1, 2, 1])

# with center:
#     #Signup Card
#     with streamlit.container(border=True):
#         streamlit.header("Sign Up")

#         with streamlit.form("signup_form", border=False):
#         #Makes first and last name input boxes next to each other
#             col1, col2 = streamlit.columns(2)

#             #KSU Email and Password entry
#             user_email = streamlit.text_input(label="Email")
#             reg_password = streamlit.text_input(label="Pasword", type="password")
#             conf_password = streamlit.text_input(label="Confirm Password", type="password")
#             submitted = streamlit.form_submit_button("Register", type="primary")

#         if submitted:
#             if reg_password != conf_password:
#                 streamlit.error("Passwords do not match.")
#             elif signup_user_account(user_email, reg_password):
#                 streamlit.success("Account created. You can log in now.")
#             else:
#                 streamlit.error("That email is already registered.")
#         streamlit.page_link("./pages/login.py", label="or Login")



#=============================================================================================
import re
import streamlit
from src.database import get_connection
from src.passwords import signup_user_account
from api.auth_api import get_account
from api.roster_api import enrolled_classes
from src.style import setup_page, brand_header

setup_page("Sign Up | CheckIn", hide_sidebar=True)
conn = get_connection()

_, center, _ = streamlit.columns([1, 2, 1])

with center:
    brand_header("Create your account")

    with streamlit.form("signup_form", border=False):
        first_name = streamlit.text_input(label="First name")
        last_name = streamlit.text_input(label="Last name")
        user_email = streamlit.text_input(label="Email")
        reg_password = streamlit.text_input(label="Password", type="password")
        conf_password = streamlit.text_input(label="Confirm Password", type="password")
        submitted = streamlit.form_submit_button("Register", type="primary")

    if submitted:
        if not first_name.strip() or not last_name.strip():
            streamlit.error("Please enter your first and last name.")
        elif not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", user_email.strip()):
            streamlit.error("Please enter a valid email address.")
        elif reg_password != conf_password:
            streamlit.error("Passwords do not match.")
        elif signup_user_account(user_email, reg_password, first_name, last_name):
            if (
                conn.execute(
                    """
                    SELECT * FROM admin;
                    """
            ).fetchall() == []):
                conn.execute(
                    """
                    INSERT INTO admin (id) SELECT id FROM accounts WHERE email = ?
                    """,
                    (user_email.strip().lower(),)
                )
                conn.commit()
            streamlit.success("Account created. Log in to verify your email.")
            account = get_account(user_email.strip().lower())
            if account["role"] == "STUDENT":
                # Came from a class invite link? Join that class now.
                join_code = streamlit.session_state.get("pending_join_code")
                if join_code:
                    streamlit.info(
                        "Verify your email before joining your class."
                    )

                classes = enrolled_classes(account["id"])
                if classes:
                    streamlit.info("You're enrolled in: " + ", ".join(classes))
                else:
                    streamlit.info(
                        "To join a class, open the invite link from your professor."
                    )
        else:
            streamlit.error("That email is already registered.")

    if (
    conn.execute(
        """
        SELECT id FROM accounts;
        """
    ).fetchall() != []):
        streamlit.page_link("./pages/login.py", label="Already have an account? Log in")