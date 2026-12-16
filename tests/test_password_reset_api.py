import tempfile
import unittest
import bcrypt
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from api import password_reset_api, auth_api
from src import database


class PasswordResetApiTests(unittest.TestCase):

    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)

        patcher = patch.object(
            database, "DB_PATH",
            Path(temp_dir.name) / "attendance.db"
        )
        patcher.start()
        self.addCleanup(patcher.stop)

        database.init_db()

        self.email = "student@example.com"
        self.old_password = "OldPassword123"
        self.new_password = "NewPassword456"

        password_hash = bcrypt.hashpw(
            self.old_password.encode(),
            bcrypt.gensalt()
        ).decode()

        with closing(database.get_connection()) as conn, conn:
            self.account_id = conn.execute(
                """
                INSERT INTO accounts
                    (email, password_hash, email_verified)
                VALUES (?, ?, 1)
                """,
                (self.email, password_hash)
            ).lastrowid

        email_patcher = patch.object(
            password_reset_api, "send_verification_email"
        )
        self.mock_email = email_patcher.start()
        self.addCleanup(email_patcher.stop)

    def request_code(self):
        password_reset_api.request_password_reset(self.email)
        return self.mock_email.call_args.args[1]

    def get_password_hash(self):
        with closing(database.get_connection()) as conn:
            return conn.execute(
                "SELECT password_hash FROM accounts WHERE id = ?",
                (self.account_id,)
            ).fetchone()["password_hash"]

    def test_code_generation(self):
        code = self.request_code()

        self.assertEqual(len(code), 6)
        self.assertTrue(code.isdigit())

        self.mock_email.assert_called_once_with(
            self.email, code, purpose="password_reset"
        )

        with closing(database.get_connection()) as conn:
            record = conn.execute(
                "SELECT code_hash FROM password_reset WHERE account_id = ?",
                (self.account_id,)
            ).fetchone()

        self.assertNotEqual(record["code_hash"], code)

        self.assertTrue(
            bcrypt.checkpw(
                code.encode(),
                record["code_hash"].encode()
            )
        )

    def test_correct_code_changes_password(self):
        code = self.request_code()

        success, message = password_reset_api.reset_password(
            self.email, code, self.new_password
        )

        self.assertTrue(success)

        stored_hash = self.get_password_hash()

        self.assertTrue(
            bcrypt.checkpw(
                self.new_password.encode(),
                stored_hash.encode()
            )
        )

        self.assertFalse(
            bcrypt.checkpw(
                self.old_password.encode(),
                stored_hash.encode()
            )
        )

    def test_incorrect_code_is_rejected(self):
        code = self.request_code()
        wrong_code = "000000" if code != "000000" else "111111"

        original_hash = self.get_password_hash()

        success, message = password_reset_api.reset_password(
            self.email, wrong_code, self.new_password
        )

        self.assertFalse(success)
        self.assertEqual(self.get_password_hash(), original_hash)

    def test_expired_code_is_rejected(self):
        code = self.request_code()

        expired = datetime.now(timezone.utc) - timedelta(minutes=1)

        with closing(database.get_connection()) as conn, conn:
            conn.execute(
                "UPDATE password_reset SET expires_at = ? WHERE account_id = ?",
                (expired.isoformat(), self.account_id)
            )

        success, message = password_reset_api.reset_password(
            self.email, code, self.new_password
        )

        self.assertFalse(success)

    def test_attempt_limit(self):
        code = self.request_code()
        wrong_code = "000000" if code != "000000" else "111111"

        for _ in range(5):
            success, message = password_reset_api.reset_password(
                self.email, wrong_code, self.new_password
            )
            self.assertFalse(success)

        success, message = password_reset_api.reset_password(
            self.email, code, self.new_password
        )

        self.assertFalse(success)

    def test_resend_cooldown(self):
        self.request_code()

        password_reset_api.request_password_reset(self.email)

        self.assertEqual(self.mock_email.call_count, 1)

    def test_resend_after_cooldown(self):
        self.request_code()

        earlier = datetime.now(timezone.utc) - timedelta(seconds=61)

        with closing(database.get_connection()) as conn, conn:
            conn.execute(
                "UPDATE password_reset SET sent_at = ? WHERE account_id = ?",
                (earlier.isoformat(), self.account_id)
            )

        new_code = self.request_code()

        self.assertEqual(self.mock_email.call_count, 2)

        success, message = password_reset_api.reset_password(
            self.email, new_code, self.new_password
        )

        self.assertTrue(success)

    def test_code_cannot_be_reused(self):
        code = self.request_code()

        success, message = password_reset_api.reset_password(
            self.email, code, self.new_password
        )
        self.assertTrue(success)

        success, message = password_reset_api.reset_password(
            self.email, code, "AnotherPassword789"
        )
        self.assertFalse(success)

    def test_unverified_account_cannot_request_reset(self):
        with closing(database.get_connection()) as conn, conn:
            conn.execute(
                "UPDATE accounts SET email_verified = 0 WHERE id = ?",
                (self.account_id,)
            )

        password_reset_api.request_password_reset(self.email)

        self.mock_email.assert_not_called()

    def test_unknown_email_cannot_request_reset(self):
        password_reset_api.request_password_reset(
            "unknown@example.com"
        )

        self.mock_email.assert_not_called()

    def test_short_password_is_rejected(self):
        code = self.request_code()

        success, message = password_reset_api.reset_password(
            self.email, code, "short"
        )

        self.assertFalse(success)

    def test_long_password_is_rejected(self):
        code = self.request_code()

        success, message = password_reset_api.reset_password(
            self.email, code, "a" * 73
        )

        self.assertFalse(success)

    def test_sessions_are_invalidated(self):
        token = "test-session-token"

        expires = datetime.now(timezone.utc) + timedelta(hours=1)

        auth_api.create_session(
            self.account_id, token, expires
        )

        now = datetime.now(timezone.utc).isoformat()

        self.assertIsNotNone(
            auth_api.get_user_by_session(token, now)
        )

        code = self.request_code()

        success, message = password_reset_api.reset_password(
            self.email, code, self.new_password
        )

        self.assertTrue(success)

        self.assertIsNone(
            auth_api.get_user_by_session(token, now)
        )


if __name__ == "__main__":
    unittest.main()