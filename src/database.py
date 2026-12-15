import os
import sqlite3
from pathlib import Path

# database.py lives in src/, so go up one level to reach the
# project root, where schema.sql and attendance.db live.
BASE_DIR = Path(__file__).parent.parent
# Which database file to use. Defaults to attendance.db; set ATTENDANCE_DB
# (e.g. ATTENDANCE_DB=demo.db) to use a separate file, such as for class demos.
DB_PATH = BASE_DIR / os.environ.get("ATTENDANCE_DB", "attendance.db")
SCHEMA_PATH = BASE_DIR / "schema.sql"


def get_connection():
    """Open a connection to the app's SQLite database."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    """Create missing tables and migrate existing databases."""
    schema = SCHEMA_PATH.read_text()
    conn = get_connection()

    try:
        scheduled_exists = conn.execute("""
            SELECT 1 FROM sqlite_master
            WHERE type = 'table' AND name = 'scheduled'
        """).fetchone()

        if scheduled_exists:
            scheduled_columns = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(scheduled)")
            }

            if "is_cancelled" not in scheduled_columns:
                conn.execute("""
                    ALTER TABLE scheduled
                    ADD COLUMN is_cancelled BOOLEAN NOT NULL DEFAULT 0
                """)

            if "question" not in scheduled_columns:
                conn.execute("ALTER TABLE scheduled ADD COLUMN question TEXT")

        teaching_exists = conn.execute("""
            SELECT 1 FROM sqlite_master
            WHERE type = 'table' AND name = 'teaching'
        """).fetchone()

        if teaching_exists:
            teaching_columns = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(teaching)")
            }

            # Must run before the schema below, which indexes teaching.join_code.
            if "join_code" not in teaching_columns:
                conn.execute("ALTER TABLE teaching ADD COLUMN join_code TEXT")

        # Remove the old unrestricted unique index.
        existing_index = conn.execute("""
            SELECT sql FROM sqlite_master
            WHERE type = 'index'
              AND name = 'unique_class_meeting'
        """).fetchone()

        if existing_index:
            index_sql = existing_index["sql"] or ""

            if "WHERE IS_CANCELLED = 0" not in " ".join(
                index_sql.upper().split()
            ):
                conn.execute("DROP INDEX unique_class_meeting")

        # Create missing tables and the corrected index.
        conn.executescript(schema)
 # Migrate existing accounts for email verification.
        account_columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(accounts)")
        }

        if "email_verified" not in account_columns:
            conn.execute("""
                ALTER TABLE accounts
                ADD COLUMN email_verified BOOLEAN NOT NULL DEFAULT 0
                CHECK (email_verified IN (0, 1))
            """)

        # Migrate existing student records to support email identification.
        student_columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(student)")
        }

        if "email" not in student_columns:
            conn.execute("""
                ALTER TABLE student
                ADD COLUMN email VARCHAR(255) COLLATE NOCASE
            """)

        conn.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS unique_student_email
            ON student(email COLLATE NOCASE)
        """)

        # Migrate older attendance tables.
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(attendance)")
        }

        if "attendance_status" not in columns:
            conn.execute("""
                ALTER TABLE attendance
                ADD COLUMN attendance_status TEXT NOT NULL DEFAULT 'Present'
                CHECK (attendance_status IN ('Present', 'Absent', 'Not recorded'))
            """)
        # Migrate older enrollment tables.
        enrolled_columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(enrolled)")
        }

        if "enrolled_at" not in enrolled_columns:
            conn.execute("""
                ALTER TABLE enrolled
                ADD COLUMN enrolled_at TEXT DEFAULT NULL
            """)
        if "removed_at" not in enrolled_columns:
            conn.execute("""
                ALTER TABLE enrolled
                ADD COLUMN removed_at TEXT DEFAULT NULL
            """)
        conn.commit()

    finally:
        conn.close()


def get_text_size(account_id):
    """Get the saved text size for an account."""
    conn = get_connection()
    try:
        result = conn.execute(
            "SELECT text_size FROM account_settings WHERE id = ?",
            (account_id,)
        ).fetchone()

        if result is None:
            return 18

        return result["text_size"]
    finally:
        conn.close()


def update_text_size(account_id, text_size):
    """Save the selected text size for an account."""
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO account_settings (id, text_size)
            VALUES (?, ?)
            ON CONFLICT(id)
            DO UPDATE SET text_size = excluded.text_size
            """,
            (account_id, text_size)
        )
        conn.commit()
    finally:
        conn.close()


# Make sure the database and tables exist as soon as any page
# imports this module. Python only runs this once per server
# start, not on every Streamlit rerun
init_db()