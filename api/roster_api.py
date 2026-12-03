"""Class rosters by email: professors add students by email, and each
student's login is linked to their roster entry by that same email,
whichever happens first (roster or sign-up)."""

import re
import secrets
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

# ---------------------------------------------------------------------------
# Class invite links: one secret link per class, like a Discord invite.
# ---------------------------------------------------------------------------

def _check_teacher(conn, teacher_account_id, teaching_id):
    """Stop unless this account teaches this class."""
    teaches = conn.execute(
        """SELECT 1 FROM teaching t
           JOIN teacher te ON te.id = t.teacher_id
           WHERE t.id = ? AND te.account_id = ?""",
        (teaching_id, teacher_account_id),
    ).fetchone()
    if teaches is None:
        raise ValueError("You do not teach this class.")


def get_join_code(teacher_account_id, teaching_id, new=False):
    """Return the class's invite code, making one if it has none.

    new=True replaces the old code, so an old (leaked) link stops working.
    """
    with closing(db.get_connection()) as conn, conn:
        _check_teacher(conn, teacher_account_id, teaching_id)
        row = conn.execute(
            "SELECT join_code FROM teaching WHERE id = ?", (teaching_id,)
        ).fetchone()
        if row["join_code"] and not new:
            return row["join_code"]
        code = secrets.token_urlsafe(8)
        conn.execute(
            "UPDATE teaching SET join_code = ? WHERE id = ?", (code, teaching_id)
        )
        return code


def turn_off_join_link(teacher_account_id, teaching_id):
    """Stop the class's invite link from working."""
    with closing(db.get_connection()) as conn, conn:
        _check_teacher(conn, teacher_account_id, teaching_id)
        conn.execute(
            "UPDATE teaching SET join_code = NULL WHERE id = ?", (teaching_id,)
        )


def find_join_class(code):
    """The class behind an invite code, or None if the link is wrong or turned off."""
    if not code:
        return None
    with closing(db.get_connection()) as conn:
        return conn.execute(
            """SELECT t.id AS teaching_id, c.name, c.course_id, t.semester, t.year
               FROM teaching t JOIN class c ON c.id = t.class_id
               WHERE t.join_code = ?""",
            (code,),
        ).fetchone()


def join_class(account_id, code, first_name=None, last_name=None):
    """Enroll this login in the class behind an invite code.

    Uses the login's student record if it has one (or a roster entry with
    its email); otherwise creates one, which needs a first and last name.
    Returns the class row, or None if the link is wrong or turned off.
    """
    found = find_join_class(code)
    if found is None:
        return None
    with closing(db.get_connection()) as conn, conn:
        email = conn.execute(
            "SELECT email FROM accounts WHERE id = ?", (account_id,)
        ).fetchone()["email"]
        student = conn.execute(
            "SELECT id FROM student WHERE account_id = ?", (account_id,)
        ).fetchone()
        if student is None:
            # On a roster under this email but not linked yet? Link that entry.
            student = conn.execute(
                "SELECT id FROM student WHERE email = ? AND account_id IS NULL",
                (email,),
            ).fetchone()
            if student:
                conn.execute(
                    "UPDATE student SET account_id = ?, active = 1 WHERE id = ?",
                    (account_id, student["id"]),
                )
        if student is None:
            if not (first_name or "").strip() or not (last_name or "").strip():
                raise ValueError("Please enter your first and last name.")
            student_id = conn.execute(
                """INSERT INTO student (first_name, last_name, account_id, active, email)
                   VALUES (?, ?, ?, 1, ?)""",
                (first_name.strip(), last_name.strip(), account_id, email),
            ).lastrowid
        else:
            student_id = student["id"]
        conn.execute(
            "INSERT OR IGNORE INTO enrolled (teaching_id, student_id) VALUES (?, ?)",
            (found["teaching_id"], student_id),
        )
    return found


def has_student_record(account_id):
    """Whether this login already has a student record (so joining needs no name)."""
    with closing(db.get_connection()) as conn:
        return conn.execute(
            "SELECT 1 FROM student WHERE account_id = ?", (account_id,)
        ).fetchone() is not None