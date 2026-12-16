import secrets
import bcrypt
from contextlib import closing
from datetime import datetime, timedelta, timezone
from src import database as db
from src.email_service import send_verification_email

CODE_EXPIRATION = 10
RESEND_COOLDOWN = 60
MAX_ATTEMPTS = 5


def request_password_reset(email):
    email = email.strip().lower()
    now = datetime.now(timezone.utc)

    with closing(db.get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")

        account = conn.execute(
            """SELECT id FROM accounts
               WHERE email = ? AND email_verified = 1""",
            (email,)
        ).fetchone()

        if account is None:
            return

        account_id = account["id"]

        previous = conn.execute(
            "SELECT sent_at FROM password_reset WHERE account_id = ?",
            (account_id,)
        ).fetchone()

        if previous:
            sent_at = datetime.fromisoformat(previous["sent_at"])

            if (now - sent_at).total_seconds() < RESEND_COOLDOWN:
                return

        code = f"{secrets.randbelow(1000000):06d}"
        code_hash = bcrypt.hashpw(
            code.encode(), bcrypt.gensalt()
        ).decode()

        expires_at = now + timedelta(minutes=CODE_EXPIRATION)

        conn.execute(
            """
            INSERT INTO password_reset
                (account_id, code_hash, expires_at, sent_at, attempts)
            VALUES (?, ?, ?, ?, 0)
            ON CONFLICT(account_id) DO UPDATE SET
                code_hash = excluded.code_hash,
                expires_at = excluded.expires_at,
                sent_at = excluded.sent_at,
                attempts = 0
            """,
            (
                account_id,
                code_hash,
                expires_at.isoformat(),
                now.isoformat()
            )
        )

    send_verification_email(
        email, code, purpose="password_reset"
    )


def reset_password(email, code, new_password):
    email = email.strip().lower()
    code = code.strip()

    if len(code) != 6 or not code.isascii() or not code.isdigit():
        return False, "Enter a valid six-digit code."

    if len(new_password) < 8:
        return False, "Password must contain at least 8 characters."

    if len(new_password.encode()) > 72:
        return False, "Password is too long."

    with closing(db.get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")

        record = conn.execute(
            """
            SELECT password_reset.*
            FROM password_reset
            JOIN accounts ON accounts.id = password_reset.account_id
            WHERE accounts.email = ?
              AND accounts.email_verified = 1
            """,
            (email,)
        ).fetchone()

        if record is None:
            return False, "Invalid or expired reset code."

        now = datetime.now(timezone.utc)
        expires_at = datetime.fromisoformat(record["expires_at"])

        if now >= expires_at:
            return False, "Invalid or expired reset code."

        if record["attempts"] >= MAX_ATTEMPTS:
            return False, "Invalid or expired reset code."

        account_id = record["account_id"]

        if not bcrypt.checkpw(
            code.encode(), record["code_hash"].encode()
        ):
            conn.execute(
                """UPDATE password_reset
                   SET attempts = attempts + 1
                   WHERE account_id = ?""",
                (account_id,)
            )
            return False, "Invalid or expired reset code."

        password_hash = bcrypt.hashpw(
            new_password.encode(), bcrypt.gensalt()
        ).decode()

        conn.execute(
            "UPDATE accounts SET password_hash = ? WHERE id = ?",
            (password_hash, account_id)
        )

        conn.execute(
            "DELETE FROM password_reset WHERE account_id = ?",
            (account_id,)
        )

        conn.execute(
            "DELETE FROM sessions WHERE user_id = ?",
            (account_id,)
        )

        return True, "Password changed successfully."