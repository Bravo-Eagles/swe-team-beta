"""Class rosters by email: professors add students by email, and each
student's login is linked to their roster entry by that same email,
whichever happens first (roster or sign-up)."""

import re
from contextlib import closing

from src import database as db

EMAIL_PATTERN = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def normalize_email(email):
    """Emails are matched lowercase with no surrounding spaces, like accounts."""
    return email.strip().lower()


def link_account_to_roster(account_id, email):
    """Connect a login to the roster entry with the same email.

    Called after sign-up. Activates the student so they can check in.
    Returns True if a roster entry was linked.
    """
    with closing(db.get_connection()) as conn, conn:
        linked = conn.execute(
            """UPDATE student SET account_id = ?, active = 1
               WHERE email = ? AND account_id IS NULL""",
            (account_id, normalize_email(email)),
        ).rowcount
    return linked > 0

def enrolled_classes(account_id):
    """Names of the classes this login is enrolled in, e.g. "Software Engineering (CS 33901)"."""
    with closing(db.get_connection()) as conn:
        rows = conn.execute(
            """SELECT DISTINCT c.name, c.course_id FROM student s
               JOIN enrolled e ON e.student_id = s.id
               JOIN teaching t ON t.id = e.teaching_id
               JOIN class c ON c.id = t.class_id
               WHERE s.account_id = ? AND s.active = 1
               ORDER BY c.name""",
            (account_id,),
        ).fetchall()
    return [f"{row['name']} ({row['course_id']})" for row in rows]

def parse_roster(text):
    """Read lines like "Lelouch Lamperouge, llamper1@kent.edu".

    Returns (students, problems): students are (first, middle, last, email)
    tuples; problems are the lines that couldn't be read, with a reason.
    """
    students, problems, seen = [], [], set()
    for line in text.splitlines():
        if not line.strip():
            continue
        match = EMAIL_PATTERN.search(line)
        if match is None:
            problems.append(f"{line.strip()}: no email found")
            continue
        email = normalize_email(match.group())
        name = (line[:match.start()] + line[match.end():]).replace(",", " ").split()
        if len(name) < 2:
            problems.append(f"{line.strip()}: needs a first and last name")
        elif email in seen:
            problems.append(f"{line.strip()}: {email} is listed twice")
        else:
            seen.add(email)
            middle = " ".join(name[1:-1]) or None
            students.append((name[0], middle, name[-1], email))
    return students, problems


def add_roster_students(teacher_account_id, teaching_id, students):
    """Add (first, middle, last, email) students to a class the teacher teaches.

    Reuses a student who already has that email, links them right away if
    they already signed up, and enrolls them. Returns counts for a message.
    """
    counts = {"enrolled": 0, "already_enrolled": 0, "linked": 0}
    with closing(db.get_connection()) as conn, conn:
        teaches = conn.execute(
            """SELECT 1 FROM teaching t
               JOIN teacher te ON te.id = t.teacher_id
               WHERE t.id = ? AND te.account_id = ?""",
            (teaching_id, teacher_account_id),
        ).fetchone()
        if teaches is None:
            raise ValueError("You do not teach this class.")

        for first, middle, last, email in students:
            # Same person already in the system? Reuse them: first by roster
            # email, then by a login with that email that already has a
            # student record (e.g. created before rosters had emails).
            row = conn.execute(
                "SELECT id FROM student WHERE email = ?", (email,)
            ).fetchone() or conn.execute(
                """SELECT s.id FROM student s
                   JOIN accounts a ON a.id = s.account_id
                   WHERE a.email = ? AND s.email IS NULL""",
                (email,),
            ).fetchone()
            if row:
                student_id = row["id"]
                conn.execute(
                    "UPDATE student SET email = ? WHERE id = ? AND email IS NULL",
                    (email, student_id),
                )
            else:
                student_id = conn.execute(
                    """INSERT INTO student (first_name, middle_name, last_name, email)
                       VALUES (?, ?, ?, ?)""",
                    (first, middle, last, email),
                ).lastrowid

            # Already signed up? Link the login now instead of waiting.
            counts["linked"] += conn.execute(
                """UPDATE student
                   SET account_id = (SELECT id FROM accounts WHERE email = ?),
                       active = 1
                   WHERE id = ? AND account_id IS NULL
                     AND EXISTS (SELECT 1 FROM accounts WHERE email = ?)""",
                (email, student_id, email),
            ).rowcount

            if conn.execute(
                "INSERT OR IGNORE INTO enrolled (teaching_id, student_id) VALUES (?, ?)",
                (teaching_id, student_id),
            ).rowcount:
                counts["enrolled"] += 1
            else:
                counts["already_enrolled"] += 1
    return counts