from contextlib import closing #Explicitly close database connections to prevent file locks during testing.
import sqlite3
import datetime
import hashlib
from src import database as db



def get_account(email: str):
    query = "SELECT * FROM accounts WHERE email = ?"
    try:
        with closing(db.get_connection()) as conn, conn:
            row = conn.execute(query, (email,)).fetchone()
            return row
    except sqlite3.Error as e:
        print(email)
        print(f"An Error Occurred in get_account: {e}")
        return None

def make_account(email, pass_hash, first_name, last_name):
    query = """
        INSERT INTO accounts (email, password_hash, role)
        SELECT ?, ?, CASE WHEN NOT EXISTS (SELECT 1 FROM accounts)
                         THEN 'TEACHER' ELSE 'STUDENT' END
    """
    try:
        with closing(db.get_connection()) as conn, conn:
            cursor = conn.execute(query, (email, pass_hash))
            account_id = cursor.lastrowid
            role = conn.execute(
                "SELECT role FROM accounts WHERE id = ?", (account_id,)
            ).fetchone()["role"]
            if role == "TEACHER":
                conn.execute(
                    """INSERT INTO teacher (first_name, last_name, account_id)
                       VALUES (?, ?, ?)""",
                    (first_name, last_name, account_id),
                )
            elif role == "STUDENT":
                conn.execute(
                    """INSERT INTO student
                       (first_name, last_name, account_id, active)
                       VALUES (?, ?, ?, 1)""",
                    (first_name, last_name, account_id),
                )
            return account_id
    except sqlite3.Error as e:
        print(f"An Error Occurred: {e}")
        return False

def _hash_token(token: str):
    """Helper for session management"""
    return hashlib.sha256(token.encode()).hexdigest()

def create_session(userID, token, expires):
    cleanup_query = "DELETE FROM sessions WHERE expires < ?"

    query = """
        INSERT INTO sessions (token_hash, user_id, expires)
        VALUES (?, ?, ?)
        ON CONFLICT(user_id)
        DO UPDATE SET
            token_hash = excluded.token_hash,
            expires = excluded.expires
    """

    try:
        with closing(db.get_connection()) as conn, conn:
            conn.execute(
                cleanup_query,
                (datetime.datetime.now(datetime.timezone.utc).isoformat(),)
            )
            conn.execute(
                query,
                (_hash_token(token), userID, expires.isoformat())
            )
            return token, expires

    except sqlite3.Error as e:
        print(f"An Error Occurred: {e}")
        return None

def delete_session(token):
    query = "DELETE FROM sessions WHERE token_hash = ?"
    try:
        with closing(db.get_connection()) as conn, conn:
            cursor = conn.execute(query, (_hash_token(token),))
            return cursor.rowcount
    except sqlite3.Error as e:
        print(f"An Error Occurred: {e}")
        return None

def get_user_by_session(token_hash, curr_time):
    query = "SELECT u.id, u.email FROM sessions s JOIN accounts u ON u.id = s.user_id WHERE s.token_hash = ? AND s.expires > ?"
    try:
        with closing(db.get_connection()) as conn, conn:
            row = conn.execute(query, (_hash_token(token_hash), curr_time)).fetchone()
            # print("Get User by Session:" + str(row))
            return row
    except sqlite3.Error as e:
            print(f"An Error Occurred: {e}")
            return None
def get_user_role(user_id):
    """Validate the account role against its linked records."""
    query = """
        SELECT a.role,
            (SELECT COUNT(*) FROM teacher
            WHERE account_id = a.id) AS teacher_count,
            (SELECT COUNT(*) FROM student
            WHERE account_id = a.id) AS student_count
        FROM accounts a
        WHERE a.id = ?
    """

    try:
        with closing(db.get_connection()) as conn, conn:


            account = conn.execute(query, (user_id,)).fetchone()


            if account is None:
                return None

            if (
                account["role"] == "TEACHER"
                and account["teacher_count"] == 1
                and account["student_count"] == 0
            ):
                return "TEACHER"

            if (
                account["role"] == "STUDENT"
                and account["student_count"] == 1
                and account["teacher_count"] == 0
            ):
                return "STUDENT"

            return None
    except sqlite3.Error as e:
        print(f"Error retrieving role: {e}")
        return None

def can_join_class(user_id):
    """Check whether an account is eligible to join a class."""
    query = """
        SELECT a.role,
            (SELECT COUNT(*) FROM teacher
             WHERE account_id = a.id) AS teacher_count,
            (SELECT COUNT(*) FROM student
             WHERE account_id = a.id) AS student_count
        FROM accounts a
        WHERE a.id = ?
    """

    try:
        with closing(db.get_connection()) as conn, conn:
            account = conn.execute(query, (user_id,)).fetchone()

            return (
                account is not None
                and account["role"] == "STUDENT"
                and account["teacher_count"] == 0
                and account["student_count"] <= 1
            )

    except sqlite3.Error as e:
        print(f"Error checking join permission: {e}")
        return False