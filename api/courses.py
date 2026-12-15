import sqlite3
import re
from contextlib import closing
from datetime import datetime
from zoneinfo import ZoneInfo
from src import database as db

def create_class(class_name, course_ID):
    #Create a class
    query = "INSERT INTO class (name, course_id) VALUES (?, ?);"
    try:
        with db.get_connection() as conn:
            cursor = conn.execute(query, (class_name, course_ID))
            return cursor.lastrowid
    except sqlite3.Error as e:
        print(f"An Error Occurred: {e}")

def update_class(class_name, course_ID, class_id):
    #Updates a class row name/course id
    query = "UPDATE class SET name = ?, course_id = ? WHERE id = ?"
    try:
        with db.get_connection() as conn:
            cursor = conn.execute(query, (class_name, course_ID, class_id))
            return cursor.rowcount  # 1 = updated, 0 = no matching record
    except sqlite3.Error as e:
        print(f"An error occurred: {e}")

def get_classes(class_id=None):
    #Selects all classes
    query = "SELECT * FROM class WHERE 1=1"
    params = []

    if class_id is not None:
        query += " AND course_id = ?"
        params.append(class_id)

    try:
        with db.get_connection() as conn:
            cursor = conn.execute(query, params)

            if class_id is not None: #If searching by class_id only return one row
                return cursor.fetchone()
            else:
                return cursor.fetchall()
            
    except sqlite3.Error as e:
        print(f"An error has occured: {e}")
        return []

def get_teaching_classes(teacher_id):
    #Selects class sections that a professor is teaching based on ID
    query = """SELECT t.id AS teaching_id, t.semester, t.year,
                      c.id AS class_id, c.name, c.course_id
                    FROM teaching t 
                    JOIN class c ON c.id = t.class_id 
                    WHERE t.teacher_id = ?"""

    try:
        with db.get_connection() as conn:
            cursor = conn.execute(query, (teacher_id,))
            return cursor.fetchall()
            
    except sqlite3.Error as e:
        print(f"An error has occured: {e}")
        return []

def get_teacher_id(account_id):
    """Fetches a Teacher ID based on account ID"""
    query = "SELECT id FROM teacher WHERE account_id = ?"
    try:
  # Explicitly close the connection to prevent database file locks.
        with closing(db.get_connection()) as conn, conn:
            row = conn.execute(query, (account_id,)).fetchone()
            return row["id"] if row else None
    except sqlite3.Error as e:
        print(f"An error has occurred in get_teacher_id: {e}")
        return None

def delete_class(student_id, scheduled_id):
    #Deletes a row from the attendance table, uses a soft delete to preserve information
    query = "UPDATE attendance SET is_deleted = 1 WHERE scheduled_id = ? AND student_id = ?"

    try:
        with db.get_connection() as conn:
            cursor = conn.execute(query, (scheduled_id, student_id))

            return cursor.rowcount()
    except sqlite3.Error as e:
        print(f"An error has occured: {e}")
        return []
        


def get_class_roster(teaching_id):
    """Fetches a sections roster"""
    query = """SELECT s.id, s.first_name, s.middle_name, s.last_name, s.active
               FROM student s
               JOIN enrolled e ON e.student_id = s.id
              WHERE e.teaching_id = ?
               AND e.removed_at IS NULL
               ORDER BY s.last_name, s.first_name"""
    try:
        with db.get_connection() as conn:
            return conn.execute(query, (teaching_id,)).fetchall()
    except sqlite3.Error as e:
        print(f"An error has occurred in get_class_roster: {e}")
        return []


def get_teaching_section(teaching_id, teacher_id):
    #Accepts in a teachingID and teacherID and validates that the teacher owns that section.
    query = """SELECT t.id AS teaching_id, t.semester, t.year, t.join_code,
                      c.name, c.course_id
               FROM teaching t
               JOIN class c ON c.id = t.class_id
               WHERE t.id = ? AND t.teacher_id = ?"""
    try:
        with db.get_connection() as conn:
            return conn.execute(query, (teaching_id, teacher_id)).fetchone()
    except sqlite3.Error as e:
        print(f"An error occurred in get_teaching_section: {e}")
        return None

def create_section(teacher_id, semester, year, class_id=None, class_name=None, course_id=None):
    """
    Creates a section in the teaching table for a teacher

    Pass class_id to use an existing class, or class_name + course_id to
    create a new class in the same transaction.
    Returns the new teaching id. Raises ValueError for bad input/duplicates.
    """
    semester = (semester or "").strip()
    if not semester or not year:
        raise ValueError("Semester and year are required.")

    with db.get_connection() as conn:
        if class_id is None:
            class_name = (class_name or "").strip()
            course_id = (course_id or "").strip().upper()
            if not class_name or not course_id:
                raise ValueError("Class name and course ID are required.")
            if conn.execute("SELECT 1 FROM class WHERE course_id = ?", (course_id,)).fetchone():
                raise ValueError(f"A class with course ID {course_id} already exists. Pick it from the list instead.")
            class_id = conn.execute(
                "INSERT INTO class (name, course_id) VALUES (?, ?)",
                (class_name, course_id),
            ).lastrowid

        if conn.execute(
            """SELECT 1 FROM teaching
               WHERE teacher_id = ? AND class_id = ? AND semester = ? AND year = ?""",
            (teacher_id, class_id, semester, year),).fetchone():
                raise ValueError("You already teach this class in that semester.")

        return conn.execute(
            """INSERT INTO teaching (teacher_id, class_id, semester, year)
               VALUES (?, ?, ?, ?)""",
            (teacher_id, class_id, semester, year),
        ).lastrowid


def search_addable_students(teaching_id, first="", middle="", last="", limit=25):
    """Active students NOT yet enrolled in this section, filtered by name."""

    conditions = [
        "s.active = 1",
        "NOT EXISTS (SELECT 1 FROM enrolled e WHERE e.student_id = s.id AND e.teaching_id = ? AND e.removed_at IS NULL)"
    ]

    params = [teaching_id]

    #These escapes fix and issue with LIKE where a professor could import non-sanitized wildcard characters to view a ton of students
    def wildlike(val):
        return (val.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_"))


    if first.strip():
        conditions.append(r"s.first_name LIKE ? ESCAPE '\'")
        params.append(f"%{wildlike(first.strip())}%")


    if middle.strip():
            conditions.append(r"s.middle_name LIKE ? ESCAPE '\'")
            params.append(f"%{wildlike(middle.strip())}%")

    if last.strip():
            conditions.append(r"s.last_name LIKE ? ESCAPE '\'")
            params.append(f"%{wildlike(last.strip())}%")

    if len(params) == 1:
        return []

    params.append(limit)

    query = rf"""
    SELECT s.id, s.first_name, s.middle_name, s.last_name
        FROM student s
        WHERE {' AND '.join(conditions)}
        ORDER BY s.last_name, s.first_name
        LIMIT ?
"""
    with db.get_connection() as conn:
        students = [dict(r) for r in conn.execute("SELECT * FROM student WHERE first_name LIKE '%Bruce%'").fetchall()]
        enrolled = [dict(r) for r in conn.execute("SELECT * FROM enrolled WHERE teaching_id = 1").fetchall()]

        results = conn.execute(query, params).fetchall()
        return results

def add_students_to_section(teaching_id, student_ids):
    """Enroll students; skips duplicates and inactive/unknown ids. Returns count added."""
    added = 0
    with db.get_connection() as conn:
        for sid in student_ids:
            added += conn.execute(
                """INSERT OR IGNORE INTO enrolled (teaching_id, student_id)
                   SELECT ?, id FROM student WHERE id = ? AND active = 1""",
                (teaching_id, sid),
            ).rowcount
    return added

def create_and_enroll_student(
    teaching_id, teacher_id, first_name, middle_name, last_name, email=None
):
    """Create or find a student and enroll them in a class."""

    first_name = first_name.strip()
    middle_name = (middle_name or "").strip() or None
    last_name = last_name.strip()
    # Normalize and validate the student's email address.
    email = (email or "").strip().lower()

    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValueError("Please enter a valid student email address.")

    if len(email) > 255:
        raise ValueError("Email address is too long.")
    if not first_name or not last_name:
        raise ValueError("First and last names are required.")

    if any(len(name) > 70 for name in
           (first_name, middle_name or "", last_name)):
        raise ValueError("Names cannot exceed 70 characters.")

    enrolled_at = datetime.now(
        ZoneInfo("America/New_York")
    ).replace(tzinfo=None).isoformat(sep=" ", timespec="seconds")

    with db.get_connection() as conn:

        # Verify professor owns the class.
        section = conn.execute(
            """
            SELECT id FROM teaching
            WHERE id = ? AND teacher_id = ?
            """,
            (teaching_id, teacher_id),
        ).fetchone()

        if section is None:
            raise ValueError("You do not teach this class.")

          # Find an existing student by roster email or linked account email.
        matches = conn.execute(
            """
            SELECT s.id FROM student s
            LEFT JOIN accounts a ON a.id = s.account_id
            WHERE s.email = ? COLLATE NOCASE
               OR a.email = ? COLLATE NOCASE
            """,
            (email, email),
        ).fetchall()

        if len(matches) > 1:
            raise ValueError("Multiple student records match this email.")

        if matches:
            student_id = matches[0]["id"]
        else:
            student_id = conn.execute(
                """
                INSERT INTO student
                    (first_name, last_name, email, active)
                VALUES (?, ?, ?, 0)
                """,
                (first_name, last_name, email),
            ).lastrowid

        # Enroll the student with the current timestamp. Removes unenrolled at entry
        added = conn.execute(
            """
            INSERT INTO enrolled (teaching_id, student_id, enrolled_at, removed_at)
            VALUES (?, ?, ?, NULL)
            ON CONFLICT (teaching_id, student_id)
            DO UPDATE SET
                enrolled_at = excluded.enrolled_at,
                removed_at = NULL
            WHERE enrolled.removed_at IS NOT NULL
            """,
            (teaching_id, student_id, enrolled_at),
        ).rowcount

        if not added:
            raise ValueError(
                "This student is already enrolled in this class."
            )

        return student_id

def remove_student_from_section(teaching_id, teacher_id, student_id):
    """Remove a student while preserving attendance history."""

    removed_at = datetime.now(
        ZoneInfo("America/New_York")
    ).replace(tzinfo=None).isoformat(
        sep=" ", timespec="seconds"
    )

    with db.get_connection() as conn:
        removed = conn.execute(
            """
            UPDATE enrolled
            SET removed_at = ?
            WHERE teaching_id = ?
              AND student_id = ?
              AND removed_at IS NULL
              AND EXISTS (
                  SELECT 1 FROM teaching
                  WHERE id = enrolled.teaching_id
                    AND teacher_id = ?
              )
            """,
            (removed_at, teaching_id, student_id, teacher_id),
        ).rowcount

        if not removed:
            raise ValueError(
                "Unable to remove student from this class."
            )
