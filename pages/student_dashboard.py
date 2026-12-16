
import streamlit as st
from src.passwords import require_role
from src import database as db
from datetime import date, datetime, timedelta
from src.sidebar import sidebar
from src.style import setup_page
from zoneinfo import ZoneInfo

# Require login
# Require student permissions
user = require_role(["STUDENT"])
setup_page("Student Dashboard", layout="wide", gradient=False)
sidebar()


# Retrieve student information
def get_student_by_account_id(account_id):
    """Retrieve the student linked to the logged-in account."""

    with db.get_connection() as conn:
        student = conn.execute(
            """
            SELECT id, first_name, last_name
            FROM student
            WHERE account_id = ?
            """,
            (account_id,)
        ).fetchone()

    return student


# Retrieve enrolled classes
def get_enrolled_classes(student_id):
    """Retrieve all classes a student is enrolled in."""

    with db.get_connection() as conn:
        classes = conn.execute(
            """
            SELECT
                c.id AS class_id,
                c.name AS class_name,
                c.course_id,
                t.id AS teaching_id,
                t.semester,
                t.year
            FROM enrolled e
            JOIN teaching t ON e.teaching_id = t.id
            JOIN class c ON t.class_id = c.id
            WHERE e.student_id = ?
            AND e.removed_at IS NULL
            ORDER BY t.year DESC, t.semester
            """,
            (student_id,)
        ).fetchall()

    return classes


# Retrieve individual class information
def get_class_details(teaching_id, student_id):
    """Retrieve class information if the student is enrolled."""

    with db.get_connection() as conn:
        course = conn.execute(
            """
            SELECT
                c.name AS class_name,
                c.course_id,
                t.semester,
                t.year
            FROM enrolled e
            JOIN teaching t ON e.teaching_id = t.id
            JOIN class c ON t.class_id = c.id
            WHERE e.student_id = ?
            AND t.id = ?
            AND e.removed_at IS NULL
            """,
            (student_id, teaching_id)
        ).fetchone()

    return course


# Retrieve attendance history
def get_attendance_history(teaching_id, student_id):
    """Retrieve scheduled sessions and attendance records."""

    with db.get_connection() as conn:
        records = conn.execute(
            """
            SELECT
                s.id AS scheduled_id,
                s.date,
                s.start_time,
                s.end_time,
                a.check_in_time,
                a.attendance_status,
                e.question,
                e.answer,
                e.submitted_at
            FROM scheduled s
            JOIN enrolled en
                ON s.teaching_id = en.teaching_id
                AND en.student_id = ?
            LEFT JOIN attendance a
                ON s.id = a.scheduled_id
                AND a.student_id = en.student_id
                AND a.is_deleted = 0
            LEFT JOIN exit_slip e
                ON e.scheduled_id = s.id
                AND e.student_id = en.student_id
            WHERE s.teaching_id = ?
                AND s.is_cancelled = 0
                AND en.removed_at IS NULL
                AND (
                    en.enrolled_at IS NULL
                    OR datetime(en.enrolled_at) <=
                    datetime(s.date || ' ' || s.start_time)
                )
            ORDER BY s.date DESC, s.start_time DESC
            """,
            (student_id, teaching_id)
        ).fetchall()

    return records
def get_meeting_status(record):
    now = datetime.now(
        ZoneInfo("America/New_York")
    ).replace(tzinfo=None)

    start = datetime.fromisoformat(
        f"{record['date']}T{record['start_time']}"
    )

    if now < start:
        return "Upcoming"

    if not record["end_time"]:
        return "Unknown"

    end = datetime.fromisoformat(
        f"{record['date']}T{record['end_time']}"
    )

    if now < end:
        return "Active"

    return "Completed"
#Helper to determine filter dates
def get_filter_date_range(filter_value):
    now = datetime.now(
        ZoneInfo("America/New_York")
    ).replace(tzinfo=None)

    if filter_value == 1: #Today
        start = now.replace( hour=0, minute=0, second=0, microsecond=0)
    elif filter_value == 2: #Past week
        start = (now - timedelta(weeks=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    elif filter_value == 3: #Past month
        start = (now - timedelta(days=30)).replace(hour=0, minute=0, second=0, microsecond=0)
    else: #0 or unknown: no filtering
        return None
    return start, now

def filter_records(records, filter_value):
    filter_range = get_filter_date_range(filter_value)
    if(filter_range is None):
        return records
    start, end = filter_range
    result = []
    for record in records:
        session_start = datetime.fromisoformat(f"{record["date"]}T{record["start_time"]}")
        if start<= session_start <= end:
            result.append(record)
    return result


# Retrieve logged-in student
student = get_student_by_account_id(user["id"])

if student is None:
    st.warning("No student profile is linked to your account.")
    st.stop()


# Track which screen is displayed
if "show_class_details" not in st.session_state:
    st.session_state["show_class_details"] = False


# Display individual class details
if st.session_state["show_class_details"]:

    teaching_id = st.session_state.get("selected_teaching_id")

    if teaching_id is None:
        st.warning("Please select a class.")
        st.session_state["show_class_details"] = False
        st.rerun()

    course = get_class_details(teaching_id, student["id"])

    if course is None:
        st.error("You are not enrolled in this class.")
        st.session_state["show_class_details"] = False
        st.stop()

    st.title(course["class_name"])
    st.caption(
        f"{course['course_id']} | "
        f"{course['semester']} {course['year']}"
    )

    if st.button("← Back to Dashboard"):
        st.session_state["show_class_details"] = False
        st.rerun()

    st.divider()

    st.header("Attendance Summary")

    records = get_attendance_history(teaching_id, student["id"])

    completed_sessions = [
        record for record in records
        if get_meeting_status(record) == "Completed"
    ]

    total_sessions = len(completed_sessions)

    attended_sessions = sum(
        1 for record in completed_sessions
        if record["attendance_status"] == "Present"
    )

    if total_sessions > 0:
        attendance_percentage = (
            attended_sessions / total_sessions
        ) * 100
    else:
        attendance_percentage = 0

    col1, col2, col3 = st.columns(3)

    col1.metric("Sessions Held", total_sessions)
    col2.metric("Sessions Attended", attended_sessions)
    col3.metric("Attendance Rate", f"{attendance_percentage:.1f}%")

    st.divider()

    st.header("Attendance History")

    #Filter Box
    with st.container(horizontal=True):
        DATE_FILTER_OPTIONS = {"All": 0, "Today": 1, "Past Week": 2, "Past Month": 3}
        filter_label = st.selectbox(r"$\textsf{\large Filter}$", options=list(DATE_FILTER_OPTIONS.keys()), width = 250, on_change="rerun")
        filter_option = DATE_FILTER_OPTIONS[filter_label]

    if not records:
        st.info("No scheduled class sessions found.")
    else:
        filtered_records = filter_records(records, filter_option)
        for record in filtered_records:
            with st.container(border=True):
                st.write(f"**Date:** {record['date']}")
                st.write(
                    f"**Time:** {record['start_time']} - "
                    f"{record['end_time']}"
                )

                status = get_meeting_status(record)

                if status == "Upcoming":
                    st.info("Upcoming session")
                elif status == "Active":
                    st.info("Active session")
                elif status == "Unknown":
                    st.warning("Meeting end time unavailable")
                else:
                    st.caption("Completed session")

                if status != "Upcoming":
                    if record["attendance_status"] == "Present":
                        st.success("Present")
                    elif record["attendance_status"] == "Absent":
                        st.error("Absent")
                    else:
                        st.warning("Not recorded")


                #Show responses to exitslip
                if record["question"]:
                    with st.expander("Show Question Response", key=record):
                        st.subheader(f"Q: {record["question"]}")
                        st.text(f"A: {record["answer"]}")
                else:
                    st.caption("No Question Response")



# Display student dashboard
else:

    st.title("Student Dashboard")
    st.subheader(f"Welcome, {student['first_name']}!")
    st.caption(user["email"])

    st.divider()

    st.header("My Classes")

    classes = get_enrolled_classes(student["id"])

    if not classes:
        st.info("You are not currently enrolled in any classes.")

    else:
        for course in classes:
            with st.container(border=True, key=f"card_class_{course['teaching_id']}"):
                st.subheader(course["class_name"])
                st.write(f"Course ID: {course['course_id']}")
                st.write(f"Semester: {course['semester']} {course['year']}")

                if st.button(
                    "View Class",
                    type="primary",
                    key=f"view_class_{course['teaching_id']}",
                ):
                    st.session_state["selected_teaching_id"] = course["teaching_id"]
                    st.session_state["show_class_details"] = True
                    st.rerun()
