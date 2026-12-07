import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from api import auth_api, courses
from src import database


class AuthApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        patcher = patch.object(
            database, "DB_PATH", Path(self.temp_dir.name) / "attendance.db"
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        database.init_db()

    def test_first_account_is_a_teacher_with_a_profile(self):
        teacher_account_id = auth_api.make_account(
            "teacher@example.com", "hash", "Taylor", "Teacher"
        )

        self.assertEqual(auth_api.get_user_role(teacher_account_id), "TEACHER")
        self.assertIsNotNone(courses.get_teacher_id(teacher_account_id))

        student_account_id = auth_api.make_account(
            "student@example.com", "hash", "Sam", "Student"
        )
        self.assertEqual(auth_api.get_user_role(student_account_id), "STUDENT")
        self.assertIsNone(courses.get_teacher_id(student_account_id))

    def test_rejects_mismatched_account_role(self):
        account_id = auth_api.make_account(
            "teacher@example.com", "hash", "Taylor", "Teacher"
        )

        conn = database.get_connection()
        try:
            conn.execute(
                "UPDATE accounts SET role = ? WHERE id = ?",
                ("STUDENT", account_id)
            )
            conn.commit()
        finally:
            conn.close()

        self.assertIsNone(auth_api.get_user_role(account_id))

if __name__ == "__main__":
    unittest.main()
