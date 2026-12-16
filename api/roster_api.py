"""Class invite links: one secret link per class, like a Discord invite.

The professor shares the link; students open it, sign up or log in, and
are enrolled in the class.
"""

import secrets
from contextlib import closing
from datetime import datetime
from zoneinfo import ZoneInfo
from api.auth_api import can_join_class
from src import database as db

CLASS_TIMEZONE = ZoneInfo("America/New_York")


def enrolled_classes(account_id):
    """Names of the classes this login is enrolled in, e.g. "Software Engineering (CS 33901)"."""
    with closing(db.get_connection()) as conn:
        rows = conn.execute(
            """SELECT DISTINCT c.name, c.course_id FROM student s
               JOIN enrolled e ON e.student_id = s.id
               JOIN teaching t ON t.id = e.teaching_id
               JOIN class c ON c.id = t.class_id
               WHERE s.account_id = ? AND s.active = 1
                 AND e.removed_at IS NULL
               ORDER BY c.name""",
            (account_id,),
        ).fetchall()
    return [f"{row['name']} ({row['course_id']})" for row in rows]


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

    Uses the login's student record if it has one; otherwise creates one,
    which needs a first and last name. Returns the class row, or None if the
    link is wrong or turned off. Raises ValueError if the professor removed
    this student from the class.
    """
    found = find_join_class(code)
    if found is None:
        return None
    with closing(db.get_connection()) as conn, conn:
        if not can_join_class(account_id):
            raise ValueError(
                "Only eligible student accounts can join a class."
            )

        account = conn.execute(
            "SELECT email, email_verified FROM accounts WHERE id = ?",
            (account_id,),
        ).fetchone()

        if account is None or not account["email_verified"]:
            raise ValueError(
                "You must verify your email before joining a class."
            )
        student = conn.execute(
            "SELECT id FROM student WHERE account_id = ?", (account_id,)
        ).fetchone()
        if student is None:
            if not (first_name or "").strip() or not (last_name or "").strip():
                raise ValueError("Please enter your first and last name.")
            student_id = conn.execute(
                """INSERT INTO student (first_name, last_name, account_id, active)
                   VALUES (?, ?, ?, 1)""",
                (first_name.strip(), last_name.strip(), account_id),
            ).lastrowid
        else:
            student_id = student["id"]

        # A removed student can't rejoin with the link; the professor decides.
        removed = conn.execute(
            """SELECT 1 FROM enrolled
               WHERE teaching_id = ? AND student_id = ? AND removed_at IS NOT NULL""",
            (found["teaching_id"], student_id),
        ).fetchone()
        if removed:
            raise ValueError(
                "You were removed from this class. Ask your professor to add you back."
            )

        # Same timestamp format as the professor's "Add student" (#112).
        enrolled_at = datetime.now(CLASS_TIMEZONE).replace(tzinfo=None).isoformat(
            sep=" ", timespec="seconds"
        )
        conn.execute(
            """INSERT OR IGNORE INTO enrolled (teaching_id, student_id, enrolled_at)
               VALUES (?, ?, ?)""",
            (found["teaching_id"], student_id, enrolled_at),
        )
    return found

def has_student_record(account_id):
    """Check for a linked record or a matching verified email."""
    with closing(db.get_connection()) as conn:
        return conn.execute(
            """
            SELECT 1
            FROM student s
            JOIN accounts a ON a.id = ?
            WHERE s.account_id = a.id
               OR (
                   a.email_verified = 1
                   AND s.email = a.email COLLATE NOCASE
                   AND s.account_id IS NULL
               )
            """,
            (account_id,),
        ).fetchone() is not None
