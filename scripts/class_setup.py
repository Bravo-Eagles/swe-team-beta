"""Set up a class for an NFC check-in demo.

Creates a demo professor, a class with a meeting starting now, a login for
every student in STUDENTS (all sharing one password), and registers the NFC
tags to the professor. Safe to run again: it reuses what already exists and
restarts the meeting, e.g. if class starts late.

Run from the project root:
    ATTENDANCE_DB=demo.db uv run python -m scripts.class_setup
"""

from contextlib import closing
from datetime import datetime, timedelta

from api.checkin_api import CLASS_TIMEZONE
from src.database import get_connection
from src.passwords import hash_password

# Students as (first name, last initial). Logins become e.g. lucasd@example.com.
STUDENTS = [
    ("Inshaal", "A"), ("Connor", "B"), ("Branson", "B"), ("Henry", "C"), ("Gustavo", "C"),
    ("Antonio", "C"), ("Samuel", "C"), ("Lucas", "D"), ("Gregory", "D"), ("Matthew", "D"),
    ("Jared", "D"), ("Zora", "D"), ("Khalia", "D"), ("Jacob", "D"), ("Taylor", "D"),
    ("Imara", "D"), ("Reynaldo", "G"), ("Gurmanjot", "S"), ("Bishop", "H"), ("Shagai", "H"),
    ("Kari", "H"), ("Tyler", "H"), ("Mushfika", "J"), ("Cayden", "J"), ("Sumedh", "J"),
    ("Devin", "K"), ("Harpreet", "K"), ("Jakub", "K"), ("Lucas", "K"), ("TJ", "L"),
    ("Alivia", "L"), ("Caleb", "M"), ("Aidan", "M"), ("Niesha", "M"), ("Zane", "R"),
    ("Andrew", "R"), ("Vivian", "S"), ("Logan", "S"), ("Humayra", "S"), ("Brian", "S"),
    ("Himanshukumar", "S"), ("Daman", "S"), ("Gursimar", "S"), ("Elizabeth", "S"), ("Caleb", "S"),
    ("Pranav", "T"), ("Lamir", "T"), ("Utkarsh", "T"), ("Brendan", "V"), ("Billy", "V"),
    ("Matthew", "W"), ("Aliana", "W"), ("Garrett", "W"), ("Nathan", "Y"), ("Wrenn", "Z"),
]

# UIDs of the NFC tags passed around the class (read each one in NFC.cool).
TAG_UIDS = [
    "0459205abd2390",
]

SHARED_PASSWORD = "Password123"
EMAIL_DOMAIN = "example.com"

PROFESSOR_EMAIL = "demo.professor@example.com"
PROFESSOR_PASSWORD = "DemoProfessor26!"
PROFESSOR_FIRST, PROFESSOR_LAST = "Demo", "Professor"

CLASS_NAME = "Software Engineering"
COURSE_ID = "CS 33901"
SEMESTER, YEAR = "Fall", 2026
CLASS_MINUTES = 75   # how long check-in stays open after running this


def student_email(first, last_initial):
    """Turn ("Lucas", "D") into "lucasd@example.com"."""
    name = f"{first}{last_initial}".replace(" ", "").lower()
    return f"{name}@{EMAIL_DOMAIN}"


def student_logins():
    """Return (first, last_initial, email) for every student.

    Stops the script if two students would get the same email, since
    accounts.email must be unique and one of them couldn't log in.
    """
    logins = []
    seen = set()
    for first, last_initial in STUDENTS:
        email = student_email(first, last_initial)
        if email in seen:
            raise SystemExit(
                f"Two students would both log in as {email}. "
                "Change one of them in STUDENTS."
            )
        seen.add(email)
        logins.append((first, last_initial, email))
    return logins


def get_or_create_account(conn, email, role, password_hash):
    """Return the id of the account with this email, creating it if needed."""
    row = conn.execute(
        "SELECT id FROM accounts WHERE email = ?", (email,)
    ).fetchone()
    if row:
        return row["id"]
    return conn.execute(
        "INSERT INTO accounts (email, password_hash, role) VALUES (?, ?, ?)",
        (email, password_hash, role),
    ).lastrowid


def get_or_create_professor(conn):
    """Return the demo professor's teacher id, creating them if needed."""
    account_id = get_or_create_account(
        conn, PROFESSOR_EMAIL, "TEACHER", hash_password(PROFESSOR_PASSWORD)
    )
    row = conn.execute(
        "SELECT id FROM teacher WHERE account_id = ?", (account_id,)
    ).fetchone()
    if row:
        return row["id"]
    return conn.execute(
        "INSERT INTO teacher (first_name, last_name, account_id) VALUES (?, ?, ?)",
        (PROFESSOR_FIRST, PROFESSOR_LAST, account_id),
    ).lastrowid

def get_or_create_section(conn, teacher_id):
    """Return the teaching id for the demo class, creating it if needed."""
    row = conn.execute(
        "SELECT id FROM class WHERE course_id = ?", (COURSE_ID,)
    ).fetchone()
    if row:
        class_id = row["id"]
    else:
        class_id = conn.execute(
            "INSERT INTO class (name, course_id) VALUES (?, ?)",
            (CLASS_NAME, COURSE_ID),
        ).lastrowid

    row = conn.execute(
        """
        SELECT id FROM teaching
        WHERE teacher_id = ? AND class_id = ? AND semester = ? AND year = ?
        """,
        (teacher_id, class_id, SEMESTER, YEAR),
    ).fetchone()
    if row:
        return row["id"]
    return conn.execute(
        "INSERT INTO teaching (teacher_id, class_id, semester, year) VALUES (?, ?, ?, ?)",
        (teacher_id, class_id, SEMESTER, YEAR),
    ).lastrowid

def start_meeting(conn, teaching_id):
    """Open today's class meeting until CLASS_MINUTES from now.

    Reuses today's meeting if there is one, so all of today's answers stay
    together, and just pushes its end time back. Otherwise creates it.
    Returns (scheduled_id, end_time).
    """
    now = datetime.now(CLASS_TIMEZONE)
    today = now.date().isoformat()
    end_time = (now + timedelta(minutes=CLASS_MINUTES)).strftime("%H:%M:%S")

    row = conn.execute(
        """
        SELECT id FROM scheduled
        WHERE teaching_id = ? AND date = ? AND is_cancelled = 0
        ORDER BY start_time DESC
        LIMIT 1
        """,
        (teaching_id, today),
    ).fetchone()
    if row:
        conn.execute(
            "UPDATE scheduled SET end_time = ? WHERE id = ?", (end_time, row["id"])
        )
        return row["id"], end_time

    # Start 5 minutes ago so a slightly-off clock can't make the meeting
    # look like it hasn't started yet.
    start_time = (now - timedelta(minutes=5)).strftime("%H:%M:%S")
    scheduled_id = conn.execute(
        "INSERT INTO scheduled (teaching_id, date, start_time, end_time) VALUES (?, ?, ?, ?)",
        (teaching_id, today, start_time, end_time),
    ).lastrowid
    return scheduled_id, end_time

def add_students(conn, teaching_id):
    """Create a login, student row and enrollment for everyone in STUDENTS.

    Returns the list of (first, last_initial, email) for the summary.
    """
    # bcrypt is slow on purpose, so hash the shared password once and reuse it.
    password_hash = hash_password(SHARED_PASSWORD)
    logins = student_logins()

    for first, last_initial, email in logins:
        account_id = get_or_create_account(conn, email, "STUDENT", password_hash)

        row = conn.execute(
            "SELECT id FROM student WHERE account_id = ?", (account_id,)
        ).fetchone()
        if row:
            student_id = row["id"]
        else:
            student_id = conn.execute(
                """
                INSERT INTO student (first_name, last_name, account_id, active)
                VALUES (?, ?, ?, 1)
                """,
                (first, last_initial, account_id),
            ).lastrowid

        conn.execute(
            "INSERT OR IGNORE INTO enrolled (teaching_id, student_id) VALUES (?, ?)",
            (teaching_id, student_id),
        )

    return logins

def normalize_uid(uid):
    """Turn e.g. "04:59:20:5A:BD:23:90" into "0459205abd2390".

    That's the form verify_tap reports, so the database lookup matches.
    """
    clean = uid.replace(":", "").replace(" ", "").lower()
    if len(clean) != 14 or any(c not in "0123456789abcdef" for c in clean):
        raise SystemExit(f"{uid!r} in TAG_UIDS doesn't look like a tag UID (14 hex characters).")
    return clean


def register_tags(conn, teacher_id):
    """Register every tag in TAG_UIDS to the demo professor. Returns the UIDs."""
    uids = [normalize_uid(uid) for uid in TAG_UIDS]
    for uid in uids:
        conn.execute(
            """
            INSERT INTO nfc_tag (uid, teacher_id) VALUES (?, ?)
            ON CONFLICT (uid) DO UPDATE SET teacher_id = excluded.teacher_id
            """,
            (uid, teacher_id),
        )
    return uids

def print_summary(logins, uids, end_time):
    """Print everything the presenter needs to put on screen."""
    print()
    print("CLASS DEMO READY")
    print("=" * 50)
    print(f"Class:              {CLASS_NAME} ({COURSE_ID})")
    print(f"Check-in open until {end_time}")
    print(f"Tags registered:    {len(uids)}  ({', '.join(uids)})")
    print(f"Professor login:    {PROFESSOR_EMAIL} / {PROFESSOR_PASSWORD}")
    print(f"Student password:   {SHARED_PASSWORD}")
    print()
    print("Student logins:")
    for first, last_initial, email in logins:
        print(f"  {first + ' ' + last_initial + '.':<20} {email}")
    print("=" * 50)


def main():
    student_logins()   # stop early if STUDENTS has a clash
    with closing(get_connection()) as conn, conn:
        teacher_id = get_or_create_professor(conn)
        teaching_id = get_or_create_section(conn, teacher_id)
        _, end_time = start_meeting(conn, teaching_id)
        logins = add_students(conn, teaching_id)
        uids = register_tags(conn, teacher_id)
    print_summary(logins, uids, end_time)


if __name__ == "__main__":
    main()