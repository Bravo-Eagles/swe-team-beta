import bcrypt
import datetime
import secrets
import time
import extra_streamlit_components as stx
import streamlit as st
from sqlite3 import Error, IntegrityError
from api import auth_api
from src.database import get_connection

COOKIE = "session_token"
LOGIN_PAGE = "./pages/login.py"
SIGNUP_PAGE = "./pages/signup.py"

def hash_password(password: str) -> str:
    """Return a bcrypt hash of the password, ready to store."""
    hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt())
    return hashed.decode()

def verify_password(password: str, stored_hash: str) -> bool:
    """Return True if the password matches the stored hash."""
    return bcrypt.checkpw(password.encode(), stored_hash.encode())

def signup_user_account(email, password, first_name, last_name):
    """Creates a User Account"""
    try:
        hashword = hash_password(password)
        acc = auth_api.make_account(
            email.strip().lower(), hashword, first_name.strip(), last_name.strip()
        )
        if acc:
            return True
        else:
            return False
    except IntegrityError:
        return False
    except Error:
        print(f"User Signup Failed")
        return False

def handle_login(email, password):
    """Handles Login Lgoic"""
    account = auth_api.get_account(email.strip().lower())
    #print(f"DEBUG: account type is {type(account)}, value is {account}")
    if account is None or not bcrypt.checkpw(password.encode(), account["password_hash"].encode()):
        print(f"Passwords do not match")
        return None #Value for invalid login
    return account["id"] #Value for successful login

def create_login_session(userID):
    token = secrets.token_urlsafe(32) #Creates token for login session
    expires = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours= 1) #Login Session expires in 1 hour
    return auth_api.create_session(userID, token, expires)

def login_user(email: str, password: str):
    """Call on login page, handles credential check, session, and cookie creation"""
    user_id = handle_login(email, password)
    if user_id is None:
        return False

    result = create_login_session(user_id)
    if result is None:
        return False
    token, expires = result
    cookies = stx.CookieManager(key="cookie_mgr_login")
    cookies.set(COOKIE, token, expires_at=expires, key="set_cookie")

    st.session_state["user"] = {"id": user_id, "email": email.strip().lower()}

    st.session_state["session_token"] = token
    print(f"[{user_id}] User logged in")
    time.sleep(0.5) #Need a hard sleep to bypass weird cookie management ik its gross
    return True

def current_user():
    """Return the logged in user or None"""

    token = (
        st.session_state.get("session_token")
        or st.context.cookies.get(COOKIE)
    )

    if token:
        now = datetime.datetime.now(
            datetime.timezone.utc
        ).isoformat()

        user = auth_api.get_user_by_session(token, now)

        if user:
            st.session_state["session_token"] = token
            st.session_state["user"] = {
                "id": user["id"],
                "email": user["email"]
            }

            return st.session_state["user"]

    st.session_state.pop("user", None)
    st.session_state.pop("session_token", None)

    return None

def require_login():
    """Call at the top of every protected page."""
    user = current_user()

    if user is None:
        print("No User in require_Login()")
        conn = get_connection()
        if conn.execute("SELECT id FROM accounts").fetchall() == []:
            conn.close()
            st.switch_page(SIGNUP_PAGE)

        conn.close()
        st.switch_page(LOGIN_PAGE)

    # Require email verification before accessing protected pages.
    from api.verification_api import is_email_verified

    if not is_email_verified(user["id"]):
        st.switch_page("./pages/verify_email.py")

    return user
def logout():
    cookies = stx.CookieManager(key="cookie_mgr")
    if not st.session_state.get("logging_out"):
        token = (st.session_state.get("session_token") or st.context.cookies.get(COOKIE))
        if token:
            auth_api.delete_session(token)

        try:
            cookies.delete(COOKIE, key="del_cookie")
        except KeyError:
            print(f"[{st.session_state["user"]["id"]}] User logged out")
        except Exception as e:
            print(f"A fatal error has occured during logout.\n{e}")

        st.session_state.pop("user", None)
        st.session_state.pop("session_token", None)
        st.session_state["logging_out"] = True
        st.stop()   # let the component render and trigger its own rerun
    st.session_state.pop("logging_out", None)
    st.switch_page(LOGIN_PAGE)
def require_role(allowed_roles):
    """Restrict page access based on the user's database role."""
    from api.auth_api import get_user_role

    user = require_login()
    role = get_user_role(user["id"])

    if role not in allowed_roles:
        st.error(
            "Access denied. You do not have permission to view this page."
        )
        st.stop()

    return user