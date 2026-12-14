import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from api import roster_api
from src import database


class InviteLinkTests(unittest.TestCase):
    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        patcher = patch.object(database, "DB_PATH", Path(temp_dir.name) / "attendance.db")
        patcher.start()
        self.addCleanup(patcher.stop)
        database.init_db()
        with closing(database.get_connection()) as conn, conn:
            conn.executescript("""
                INSERT INTO accounts (id, email, password_hash, role)
                VALUES (1, 'prof@example.com', 'x', 'TEACHER'),
                       (2, 'other.prof@example.com', 'x', 'TEACHER');
                INSERT INTO teacher (id, first_name, last_name, account_id)
                VALUES (10, 'Pat', 'Professor', 1), (11, 'Olive', 'Other', 2);
                INSERT INTO class (id, name, course_id) VALUES (30, 'Software Engineering', 'CS 33901');
                INSERT INTO teaching (id, teacher_id, class_id, semester, year)
                VALUES (40, 10, 30, 'Fall', 2026);
            """)

    def query(self, sql, params=()):
        with closing(database.get_connection()) as conn:
            return [tuple(row) for row in conn.execute(sql, params)]

    def add_account(self, email, verified = True):
        with closing(database.get_connection()) as conn, conn:
            return conn.execute(
                "INSERT INTO accounts (email, password_hash, email_verified) VALUES (?, 'x', ?)", (email, int(verified))
            ).lastrowid

    def test_invite_link_only_for_the_classes_teacher(self):
        with self.assertRaisesRegex(ValueError, "do not teach"):
            roster_api.get_join_code(2, 40)
        code = roster_api.get_join_code(1, 40)
        self.assertEqual(roster_api.get_join_code(1, 40), code)  # same link until renewed
        self.assertEqual(roster_api.find_join_class(code)["teaching_id"], 40)

    def test_new_link_and_turning_off_stop_old_links(self):
        old = roster_api.get_join_code(1, 40)
        new = roster_api.get_join_code(1, 40, new=True)
        self.assertNotEqual(old, new)
        self.assertIsNone(roster_api.find_join_class(old))
        roster_api.turn_off_join_link(1, 40)
        self.assertIsNone(roster_api.find_join_class(new))
        self.assertIsNone(roster_api.join_class(self.add_account("late@kent.edu"), new, "Late", "Student"))

    def test_unverified_student_cannot_join_class(self):
        code = roster_api.get_join_code(1, 40)
        account_id = self.add_account(
            "unverified@kent.edu", verified=False
        )

        with self.assertRaisesRegex(ValueError, "verify your email"):
            roster_api.join_class(account_id, code, "Jane", "Doe")

        self.assertEqual(self.query("SELECT id FROM student"), [])
        self.assertEqual(self.query("SELECT student_id FROM enrolled"), [])


    def test_joining_by_link_creates_and_enrolls_a_student(self):
        code = roster_api.get_join_code(1, 40)
        account_id = self.add_account("jdoe1@kent.edu")
        with self.assertRaisesRegex(ValueError, "first and last name"):
            roster_api.join_class(account_id, code)
        roster_api.join_class(account_id, code, "Jane", "Doe")
        roster_api.join_class(account_id, code, "Jane", "Doe")  # twice is harmless
        self.assertEqual(
            self.query("SELECT first_name, last_name, account_id, active FROM student"),
            [("Jane", "Doe", account_id, 1)],
        )
        self.assertEqual(roster_api.enrolled_classes(account_id), ["Software Engineering (CS 33901)"])

    def test_joining_records_when_the_student_enrolled(self):
        account_id = self.add_account("jdoe1@kent.edu")
        roster_api.join_class(account_id, roster_api.get_join_code(1, 40), "Jane", "Doe")
        [(enrolled_at,)] = self.query("SELECT enrolled_at FROM enrolled")
        self.assertIsNotNone(enrolled_at)

    def test_removed_student_cannot_rejoin_with_the_link(self):
        code = roster_api.get_join_code(1, 40)
        account_id = self.add_account("jdoe1@kent.edu")
        roster_api.join_class(account_id, code, "Jane", "Doe")
        with closing(database.get_connection()) as conn, conn:
            conn.execute("UPDATE enrolled SET removed_at = '2026-12-01 10:00:00'")
        with self.assertRaisesRegex(ValueError, "removed from this class"):
            roster_api.join_class(account_id, code)
        self.assertEqual(roster_api.enrolled_classes(account_id), [])

if __name__ == "__main__":
    unittest.main()