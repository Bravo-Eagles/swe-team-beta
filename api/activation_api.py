import secrets
import hashlib
import bcrypt

from contextlib import closing
from datetime import datetime, timedelta, timezone
from src import database as db


def hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


def create_activation_token(email):
    email = email.strip().lower()

    with closing(db.get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")

        student = conn.execute(
            """
            SELECT s.id, s.account_id
            FROM student s
            LEFT JOIN accounts a ON a.id = s.account_id
            WHERE s.email = ? COLLATE NOCASE
            OR a.email = ? COLLATE NOCASE
            """,     
            (email, email),
        ).fetchone()

        if student is None:
            raise ValueError("Student not found.")

        account = conn.execute(
            "SELECT id FROM accounts WHERE email = ? COLLATE NOCASE",
            (email,),
        ).fetchone()

        if account is not None or student["account_id"] is not None:
            return None

        token = secrets.token_urlsafe(32)
        expires_at = datetime.now(timezone.utc) + timedelta(hours=24)

        conn.execute(
            """
            INSERT INTO student_activation
                (student_id, email, token_hash, expires_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(student_id) DO UPDATE SET
                email = excluded.email,
                token_hash = excluded.token_hash,
                expires_at = excluded.expires_at
            """,
            (
                student["id"],
                email,
                hash_token(token),
                expires_at.isoformat(),
            ),
        )

        return token


def activate_account(token, password):
    if len(password) < 8:
        return False, "Password must contain at least 8 characters."

    if len(password.encode()) > 72:
        return False, "Password is too long."

    with closing(db.get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")

        record = conn.execute(
            """
            SELECT sa.*, s.account_id
            FROM student_activation sa
            JOIN student s ON s.id = sa.student_id
            WHERE sa.token_hash = ?
              AND sa.email = s.email COLLATE NOCASE
            """,
            (hash_token(token),),
        ).fetchone()

        if record is None:
            return False, "Invalid or already used activation link."

        if datetime.now(timezone.utc) >= datetime.fromisoformat(
            record["expires_at"]
        ):
            return False, "Activation link has expired."

        account = conn.execute(
            "SELECT id FROM accounts WHERE email = ? COLLATE NOCASE",
            (record["email"],),
        ).fetchone()

        if account is not None or record["account_id"] is not None:
            return False, "An account already exists. Please log in."

        password_hash = bcrypt.hashpw(
            password.encode(), bcrypt.gensalt()
        ).decode()

        account_id = conn.execute(
            """
            INSERT INTO accounts
                (email, password_hash, role, email_verified)
            VALUES (?, ?, 'STUDENT', 1)
            """,
            (record["email"], password_hash),
        ).lastrowid

        conn.execute(
            """
            UPDATE student
            SET account_id = ?, active = 1
            WHERE id = ?
            """,
            (account_id, record["student_id"]),
        )

        conn.execute(
            "DELETE FROM student_activation WHERE student_id = ?",
            (record["student_id"],),
        )

        return True, "Account activated successfully."