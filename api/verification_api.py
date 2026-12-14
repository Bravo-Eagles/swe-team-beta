import secrets
import bcrypt
from contextlib import closing
from datetime import datetime, timedelta, timezone

from src import database as db
from src.email_service import send_verification_email

CODE_EXPIRATION = 10
RESEND_COOLDOWN = 60
MAX_ATTEMPTS = 5


def is_email_verified(account_id):
    with closing(db.get_connection()) as conn:
        account = conn.execute(
            "SELECT email_verified FROM accounts WHERE id = ?",
            (account_id,),
        ).fetchone()

        return bool(account and account["email_verified"])


def request_verification_code(account_id):
    now = datetime.now(timezone.utc)

    with closing(db.get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")

        account = conn.execute(
            "SELECT email, email_verified FROM accounts WHERE id = ?",
            (account_id,),
        ).fetchone()

        if account is None:
            raise ValueError("Account not found.")

        if account["email_verified"]:
            raise ValueError("Email is already verified.")

        previous = conn.execute(
            "SELECT sent_at FROM email_verification WHERE account_id = ?",
            (account_id,),
        ).fetchone()

        if previous:
            sent_at = datetime.fromisoformat(previous["sent_at"])

            if (now - sent_at).total_seconds() < RESEND_COOLDOWN:
                raise ValueError(
                    "Please wait 60 seconds before requesting another code."
                )

        code = f"{secrets.randbelow(1000000):06d}"

        code_hash = bcrypt.hashpw(
            code.encode(), bcrypt.gensalt()
        ).decode()

        expires_at = now + timedelta(minutes=CODE_EXPIRATION)

        conn.execute(
            """
            INSERT INTO email_verification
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
                now.isoformat(),
            ),
        )

        email = account["email"]

    send_verification_email(email, code)


def verify_email(account_id, code):
    code = code.strip()

    if len(code) != 6 or not code.isascii() or not code.isdigit():
        return False, "Enter a valid six-digit code."

    with closing(db.get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")

        record = conn.execute(
            "SELECT * FROM email_verification WHERE account_id = ?",
            (account_id,),
        ).fetchone()

        if record is None:
            return False, "Request a verification code first."

        now = datetime.now(timezone.utc)
        expires_at = datetime.fromisoformat(record["expires_at"])

        if now >= expires_at:
            return False, "Code expired. Request a new code."

        if record["attempts"] >= MAX_ATTEMPTS:
            return False, "Too many attempts. Request a new code."

        if not bcrypt.checkpw(
            code.encode(), record["code_hash"].encode()
        ):
            conn.execute(
                """
                UPDATE email_verification
                SET attempts = attempts + 1
                WHERE account_id = ?
                """,
                (account_id,),
            )

            return False, "Incorrect verification code."

        conn.execute(
            "UPDATE accounts SET email_verified = 1 WHERE id = ?",
            (account_id,),
        )

        conn.execute(
            "DELETE FROM email_verification WHERE account_id = ?",
            (account_id,),
        )

        return True, "Email verified successfully."