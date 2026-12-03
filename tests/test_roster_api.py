import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from api import roster_api
from src import database


class RosterApiTests(unittest.TestCase):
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

    def add_account(self, email):
        with closing(database.get_connection()) as conn, conn:
            return conn.execute(
                "INSERT INTO accounts (email, password_hash) VALUES (?, 'x')", (email,)
            ).lastrowid

    def test_parse_roster_reads_names_emails_and_reports_problems(self):
        students, problems = roster_api.parse_roster(
            "Jane Doe, JDoe1@Kent.edu\n"
            "jsmith2@kent.edu John Q Smith\n"
            "\n"
            "Prince, prince@kent.edu\n"
            "no email here\n"
            "Jane D, jdoe1@kent.edu\n"
        )
        self.assertEqual(students, [
            ("Jane", None, "Doe", "jdoe1@kent.edu"),
            ("John", "Q", "Smith", "jsmith2@kent.edu"),
        ])
        self.assertEqual(len(problems), 3)

    def test_roster_first_then_sign_up_links_the_student(self):
        students, _ = roster_api.parse_roster("Jane Doe, jdoe1@kent.edu")
        counts = roster_api.add_roster_students(1, 40, students)
        self.assertEqual(counts, {"enrolled": 1, "already_enrolled": 0, "linked": 0})
        self.assertEqual(self.query("SELECT account_id, active FROM student"), [(None, 0)])

        account_id = self.add_account("jdoe1@kent.edu")
        self.assertTrue(roster_api.link_account_to_roster(account_id, " JDoe1@Kent.edu "))
        self.assertEqual(self.query("SELECT account_id, active FROM student"), [(account_id, 1)])
        self.assertEqual(roster_api.enrolled_classes(account_id), ["Software Engineering (CS 33901)"])
        # Linking again (or another login) can't take over the roster entry
        self.assertFalse(roster_api.link_account_to_roster(account_id, "jdoe1@kent.edu"))

    def test_sign_up_first_then_roster_links_right_away(self):
        account_id = self.add_account("jdoe1@kent.edu")
        students, _ = roster_api.parse_roster("Jane Doe, jdoe1@kent.edu")
        counts = roster_api.add_roster_students(1, 40, students)
        self.assertEqual(counts["linked"], 1)
        self.assertEqual(self.query("SELECT account_id, active FROM student"), [(account_id, 1)])

    def test_adding_twice_does_not_duplicate(self):
        students, _ = roster_api.parse_roster("Jane Doe, jdoe1@kent.edu")
        roster_api.add_roster_students(1, 40, students)
        counts = roster_api.add_roster_students(1, 40, students)
        self.assertEqual(counts, {"enrolled": 0, "already_enrolled": 1, "linked": 0})
        self.assertEqual(self.query("SELECT COUNT(*) FROM student"), [(1,)])

    def test_reuses_a_linked_student_who_has_no_email_yet(self):
        account_id = self.add_account("jdoe1@kent.edu")
        with closing(database.get_connection()) as conn, conn:
            conn.execute(
                "INSERT INTO student (first_name, last_name, account_id, active) VALUES ('Jane', 'D', ?, 1)",
                (account_id,),
            )
        students, _ = roster_api.parse_roster("Jane Doe, jdoe1@kent.edu")
        roster_api.add_roster_students(1, 40, students)
        self.assertEqual(
            self.query("SELECT email, account_id FROM student"),
            [("jdoe1@kent.edu", account_id)],
        )

    def test_only_the_classes_teacher_can_add_students(self):
        students, _ = roster_api.parse_roster("Jane Doe, jdoe1@kent.edu")
        with self.assertRaisesRegex(ValueError, "do not teach"):
            roster_api.add_roster_students(2, 40, students)
        self.assertEqual(self.query("SELECT COUNT(*) FROM student"), [(0,)])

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

    def test_joining_by_link_creates_and_enrolls_a_student(self):
        code = roster_api.get_join_code(1, 40)
        account_id = self.add_account("jdoe1@kent.edu")
        with self.assertRaisesRegex(ValueError, "first and last name"):
            roster_api.join_class(account_id, code)
        roster_api.join_class(account_id, code, "Jane", "Doe")
        roster_api.join_class(account_id, code, "Jane", "Doe")  # twice is harmless
        self.assertEqual(
            self.query("SELECT first_name, email, account_id, active FROM student"),
            [("Jane", "jdoe1@kent.edu", account_id, 1)],
        )
        self.assertEqual(roster_api.enrolled_classes(account_id), ["Software Engineering (CS 33901)"])

    def test_joining_by_link_uses_the_email_roster_entry(self):
        students, _ = roster_api.parse_roster("Jane Doe, jdoe1@kent.edu")
        roster_api.add_roster_students(1, 40, students)
        account_id = self.add_account("jdoe1@kent.edu")
        roster_api.join_class(account_id, roster_api.get_join_code(1, 40))  # no name needed
        self.assertEqual(self.query("SELECT COUNT(*) FROM student"), [(1,)])
        self.assertEqual(self.query("SELECT account_id, active FROM student"), [(account_id, 1)])

if __name__ == "__main__":
    unittest.main()