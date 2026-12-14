import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from api import verification_api
from src import database


class VerificationApiTests(unittest.TestCase):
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

        with closing(database.get_connection()) as conn, conn:
            self.account_id = conn.execute(
                """
                INSERT INTO accounts (email, password_hash)
                VALUES ('student@example.com', 'hash')
                """
            ).lastrowid

        email_patcher = patch.object(
            verification_api, "send_verification_email"
        )
        self.mock_email = email_patcher.start()
        self.addCleanup(email_patcher.stop)

    def request_code(self):
        verification_api.request_verification_code(self.account_id)
        return self.mock_email.call_args.args[1]

    def test_new_account_is_unverified(self):
        self.assertFalse(
            verification_api.is_email_verified(self.account_id)
        )

    def test_code_generation(self):
        code = self.request_code()

        self.assertEqual(len(code), 6)
        self.assertTrue(code.isdigit())

        self.mock_email.assert_called_once_with(
            "student@example.com", code
        )

        with closing(database.get_connection()) as conn:
            record = conn.execute(
                "SELECT code_hash FROM email_verification WHERE account_id = ?",
                (self.account_id,)
            ).fetchone()

        self.assertNotEqual(record["code_hash"], code)

    def test_correct_code_verifies_account(self):
        code = self.request_code()

        success, message = verification_api.verify_email(
            self.account_id, code
        )

        self.assertTrue(success)
        self.assertTrue(
            verification_api.is_email_verified(self.account_id)
        )

    def test_incorrect_code_is_rejected(self):
        code = self.request_code()
        wrong_code = "000000" if code != "000000" else "111111"

        success, message = verification_api.verify_email(
            self.account_id, wrong_code
        )

        self.assertFalse(success)
        self.assertFalse(
            verification_api.is_email_verified(self.account_id)
        )

    def test_expired_code_is_rejected(self):
        code = self.request_code()

        expired = datetime.now(timezone.utc) - timedelta(minutes=1)

        with closing(database.get_connection()) as conn, conn:
            conn.execute(
                "UPDATE email_verification SET expires_at = ? WHERE account_id = ?",
                (expired.isoformat(), self.account_id)
            )

        success, message = verification_api.verify_email(
            self.account_id, code
        )

        self.assertFalse(success)
        self.assertIn("expired", message.lower())

    def test_attempt_limit(self):
        code = self.request_code()
        wrong_code = "000000" if code != "000000" else "111111"

        for _ in range(5):
            success, message = verification_api.verify_email(
                self.account_id, wrong_code
            )
            self.assertFalse(success)

        success, message = verification_api.verify_email(
            self.account_id, code
        )

        self.assertFalse(success)
        self.assertIn("too many attempts", message.lower())

    def test_resend_cooldown(self):
        self.request_code()

        with self.assertRaisesRegex(ValueError, "60 seconds"):
            verification_api.request_verification_code(
                self.account_id
            )

    def test_resend_after_cooldown(self):
        self.request_code()

        earlier = datetime.now(timezone.utc) - timedelta(seconds=61)

        with closing(database.get_connection()) as conn, conn:
            conn.execute(
                "UPDATE email_verification SET sent_at = ? WHERE account_id = ?",
                (earlier.isoformat(), self.account_id)
            )

        new_code = self.request_code()

        self.assertEqual(self.mock_email.call_count, 2)

        success, message = verification_api.verify_email(
            self.account_id, new_code
        )

        self.assertTrue(success)

    def test_code_cannot_be_reused(self):
        code = self.request_code()

        success, message = verification_api.verify_email(
            self.account_id, code
        )
        self.assertTrue(success)

        success, message = verification_api.verify_email(
            self.account_id, code
        )
        self.assertFalse(success)


if __name__ == "__main__":
    unittest.main()