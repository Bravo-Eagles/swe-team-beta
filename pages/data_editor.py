from io import StringIO
from datetime import date, datetime, time, timedelta
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo
import streamlit as st
from api.attendance_api import list_scheduled_sessions, select_attendance_log
from api.courses import (
    get_teacher_id,
    get_teaching_section,
    get_class_roster,
    create_and_enroll_student,
    remove_student_from_section,
    search_addable_students
)
from api.roster_api import get_join_code, turn_off_join_link
from api.exit_slip_api import (
    DEFAULT_QUESTION,
    MAX_QUESTION_LENGTH,
    get_meeting_question,
    list_teacher_responses,
    set_meeting_question,
)
from src.ai_summary import summarize_responses
from requests import RequestException
from src.passwords import require_role
from api import attendance_api
from src.sidebar import sidebar
from src.style import setup_page, palette
CLASS_TIMEZONE = ZoneInfo("America/New_York")
setup_page("Data Editor", layout="wide", gradient=False)
page_palette = palette()

# --------------------------------------------------S
# HELPER FUNCTIONS
# --------------------------------------------------

def _offering_label(offering) -> str:
    return (
        f"{offering['class_name']} ({offering['course_id']}) - "
        f"{offering['semester']} {offering['year']}"
    )


def _format_time(value) -> str:
    """Display database time in 12-hour format."""
    if not value:
        return "Not set"

    return time.fromisoformat(str(value)).strftime("%I:%M %p")


def _to_24_hour(hour: int, minute: int, period: str) -> time:
    """Convert 12-hour time into a Python time object."""
    hour_24 = hour % 12

    if period == "PM":
        hour_24 += 12

    return time(hour_24, minute)


def _time_label(value: time) -> str:
    return value.strftime("%I:%M %p").lstrip("0")


def _meeting_status(session, now: datetime) -> tuple[str, int]:
    session_date = date.fromisoformat(session["date"])

    start = datetime.combine(
        session_date,
        time.fromisoformat(session["start_time"]),
    )

    if start > now:
        return "Upcoming", 0

    if session["end_time"]:
        end = datetime.combine(
            session_date,
            time.fromisoformat(session["end_time"]),
        )
# Keep the meeting ongoing until the attendance grace period ends.
        if now < end + timedelta (minutes = 15):
            return "In progress", 1

        return "Past", 2

    return "Started (end unknown)", 2


def _attendance_defaults(student, session):
    """Get the initial attendance date and time."""
    meeting_date = date.fromisoformat(session["date"])
    stored = student["check_in_time"]

    if stored and student["attendance_status"] == "Present":
        try:
            parsed = datetime.fromisoformat(str(stored))

            # Do not initialize the calendar with an invalid
            # date before the meeting.
            if parsed.date() >= meeting_date:
                return (
                    parsed.date(),
                    parsed.time().replace(second=0, microsecond=0),
                )
        except ValueError:
            pass

    return (
        meeting_date,
        time.fromisoformat(session["start_time"]).replace(
            second=0,
            microsecond=0,
        ),
    )


def _initialize_attendance_state(students, session, scheduled_id):
    """Prepare editable attendance values for a meeting."""
    state_key = f"attendance_data_{scheduled_id}"

    if state_key not in st.session_state:
        data = {}

        for student in students:
            student_id = student["student_id"]

            check_date, check_time = _attendance_defaults(
                student, session
            )

            data[student_id] = {
                "status": student["attendance_status"],
                "date": check_date,
                "time": check_time,
            }

        st.session_state[state_key] = data

    return state_key


def _time_selectors(prefix: str, default: time) -> time:
    """Show 12-hour Hour, Minute, and AM/PM selectors."""
    hour_12 = default.hour % 12 or 12
    period = "AM" if default.hour < 12 else "PM"

    hour_col, minute_col, period_col = st.columns(3)

    with hour_col:
        hour = st.selectbox(
            "Hour",
            options=list(range(1, 13)),
            index=hour_12 - 1,
            key=f"{prefix}_hour",
        )

    with minute_col:
        minute = st.selectbox(
            "Minute",
            options=list(range(60)),
            index=default.minute,
            format_func=lambda value: f"{value:02d}",
            key=f"{prefix}_minute",
        )

    with period_col:
        selected_period = st.selectbox(
            "AM / PM",
            options=["AM", "PM"],
            index=0 if period == "AM" else 1,
            key=f"{prefix}_period",
        )

    return _to_24_hour(hour, minute, selected_period)

# --------------------------------------------------
# CLICKABLE MEETING CARD
# --------------------------------------------------

def _render_meeting_card(session, now, selection_key):
    """Display a meeting card that can be selected or unselected."""

    session_id = session["id"]
    meeting_date = date.fromisoformat(session["date"])
    status, _ = _meeting_status(session, now)

    status_labels = {
        "Upcoming": "Upcoming",
        "In progress": "Ongoing",
        "Past": "Completed",
        "Started (end unknown)": "End time missing"
    }

    status_colors = {
        "Upcoming": "#88620B",
        "In progress": "#217644",
        "Past": "#596B80",
        "Started (end unknown)": "#88620B"
    }

    is_selected = (
        st.session_state[selection_key] == session_id
    )

    card_key = f"meeting_card_{session_id}"

    meeting_card(
        key=card_key,
        data={
            "month": meeting_date.strftime("%b").upper(),
            "day": meeting_date.day,
            "weekday": meeting_date.strftime("%A, %Y"),
            "time": (
                f"{_format_time(session['start_time'])} – "
                f"{_format_time(session['end_time'])}"
            ),
            "status": status_labels[status],
            "status_color": status_colors[status],
            "selected": is_selected
        },
        on_clicked_change=lambda: toggle_meeting(session_id)
    )


# Register the interactive HTML card.
meeting_card = st.components.v2.component(
    "attendance_meeting_card",

    html="""
        <button class="meeting-card" type="button">
            <span class="date-box">
                <span class="month"></span>
                <span class="day"></span>
            </span>

            <span class="meeting-details">
                <strong class="weekday"></strong>
                <span class="meeting-time"></span>
            </span>

            <span class="meeting-status"></span>
        </button>
    """,

    css=f"""
        .meeting-card {{
            display: flex;
            align-items: center;
            gap: 16px;
            width: 100%;
            background: {page_palette["contrast_bg"]};
            border: 2px solid {page_palette["card"]};
            border-radius: 10px;
            padding: 12px;
            cursor: pointer;
            text-align: left;
            font-family: inherit;
        }}

        .meeting-card:hover {{
            background: #FAF3DC;
            border-color: #E8AD00;
        }}

        .meeting-card.selected {{
            background: #FFF2C5;
            border-color: #E8AD00;
        }}

        .date-box {{
            display: flex;
            flex-direction: column;
            background: #F3E7BA;
            color: #17365D;
            min-width: 62px;
            text-align: center;
            border-radius: 8px;
            padding: 8px;
        }}

        .month {{
            font-size: 12px;
        }}

        .day {{
            font-size: 25px;
            font-weight: bold;
        }}

        .meeting-details {{
            display: flex;
            flex-direction: column;
            flex: 1;
            color: #17365D;
        }}

        .meeting-time {{
            color: #596B80;
            font-size: 14px;
            margin-top: 4px;
        }}

        .meeting-status {{
            font-size: 13px;
            font-weight: bold;
        }}

        .weekday {{
            color: {page_palette["subtitle"]}
        }}
    """,

    js="""
        export default function(component) {
            const {
                data,
                parentElement,
                setTriggerValue
            } = component;

            const card = parentElement.querySelector(
                ".meeting-card"
            );

            // Populate the card using information from Python.
            card.querySelector(".month").textContent = data.month;
            card.querySelector(".day").textContent = data.day;
            card.querySelector(".weekday").textContent = data.weekday;
            card.querySelector(".meeting-time").textContent = data.time;

            const status = card.querySelector(".meeting-status");

            status.textContent = data.status;
            status.style.color = data.status_color;

            // Highlight the selected meeting.
            card.classList.toggle("selected", data.selected);
            card.setAttribute("aria-pressed", String(data.selected));

            // Notify Python whenever the card is clicked.
            card.onclick = () => {
                setTriggerValue("clicked", true);
            };
        }
    """
)
# --------------------------------------------------
# TEACHER PERMISSIONS AND CLASS SELECTION
# --------------------------------------------------

user = require_role(["TEACHER"])
sidebar()

teacher_id = get_teacher_id(user["id"])

if teacher_id is None:
    st.error("This account is not a teacher.")
    st.stop()

raw_id = st.query_params.get("teachingID")
section = None

if raw_id and raw_id.isdigit():
    teaching_id = int(raw_id)
    section = get_teaching_section(teaching_id, teacher_id)

if section is None:
    st.error("No class selected, or you don't teach this section.")

    if st.button("Back to Classes"):
        st.switch_page("pages/prof_classes.py")

    st.stop()

st.header(section["name"])

st.caption(
    f"{section['course_id']} · "
    f"{section['semester']} {section['year']}"
)


def prepareCsv():
    virtual_file = StringIO()
    virtual_file.write("First Name, Middle Name, Last Name,")
    # List all dates
    classMeetingIds = list_scheduled_sessions(section['teaching_id'])
    for pos, i in enumerate(classMeetingIds):
        virtual_file.write(f" {i['date']} {i['start_time']}-{i['end_time']},")
    # List all Students
    studentList = get_class_roster(teaching_id)
    for pos, i in enumerate(studentList):
        virtual_file.write(f"\n{i['first_name']},{i['middle_name']},{i['last_name']},")
        for pos2, j in enumerate(classMeetingIds):
            attendance_log = select_attendance_log(student_id=i['id'], scheduled_id=j['id']) 
            if attendance_log != []:
                virtual_file.write(f"{attendance_log[0]['attendance_status']},")
            else:
                virtual_file.write(",")

    return virtual_file
    

with st.container(horizontal=True, horizontal_alignment="distribute"):
    if st.button("Back to Classes"):
        st.switch_page("pages/prof_classes.py")
    st.download_button(label="Export as CSV", data=prepareCsv, file_name=f"{section['course_id']} - {section['name']} - {section['semester']} {section['year']}", mime="text/csv")

    

# --------------------------------------------------
# INVITE LINK
# --------------------------------------------------

# Show the result of the last invite link action (set before st.rerun())
invite_flash = st.session_state.pop("invite_flash", None)
if invite_flash:
    st.success(invite_flash)

# Students open the link, sign up or log in, and are enrolled automatically
with st.expander("Invite link", expanded=True):
    if section["join_code"]:
        url = urlsplit(st.context.url or "")
        site = f"{url.scheme}://{url.netloc}" if url.netloc else ""
        st.code(f"{site}/join?code={section['join_code']}", language=None)
        st.caption(
            "Share this link with your class, e.g. in a Canvas announcement. "
            "Anyone with it can join, so turn it off once everyone is in."
        )
        new_col, off_col = st.columns(2)
        if new_col.button("New link", help="The current link stops working."):
            get_join_code(user["id"], teaching_id, new=True)
            st.session_state["invite_flash"] = "Made a new invite link. The old one no longer works."
            st.rerun()
        if off_col.button("Turn off link"):
            turn_off_join_link(user["id"], teaching_id)
            st.session_state["invite_flash"] = "Invite link turned off."
            st.rerun()
    else:
        st.caption("Create a link your students can use to join this class themselves.")
        if st.button("Create invite link", type="primary"):
            get_join_code(user["id"], teaching_id)
            st.rerun()

# --------------------------------------------------
# ADD CLASS MEETING
# --------------------------------------------------
# --------------------------------------------------
# CLASS ROSTER
# --------------------------------------------------

roster = get_class_roster(teaching_id)

@st.dialog("Remove Student", width="small")
def remove_student_dialog():

    student_names = {
        student["id"]: " ".join(filter(None, [
            student["first_name"],
            student["middle_name"],
            student["last_name"]
        ]))
        for student in roster
    }

    selected_student = st.selectbox(
        "Select a student",
        options=list(student_names.keys()),
        format_func=lambda sid: student_names[sid],
        index=None,
        placeholder="Choose a student",
    )

    st.caption(
        "The student will be removed from current and "
        "future meetings. Previous attendance records "
        "will be preserved."
    )

    st.divider()

    cancel_col, confirm_col = st.columns(2)

    with cancel_col:
        if st.button("Cancel", width="stretch"):
            st.rerun()

    with confirm_col:
        if st.button(
            "Remove Student",
            type="primary",
            width="stretch",
            disabled=selected_student is None,
        ):
            try:
                remove_student_from_section(
                    teaching_id,
                    teacher_id,
                    selected_student,
                )
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.session_state[
                    f"student_removed_{teaching_id}"
                ] = True
                st.rerun()


with st.expander("Roster", expanded=False):
    if roster:
        for student in roster:
            st.write(" ".join(filter(None, [student["first_name"],student["middle_name"],student["last_name"]])))
        if st.button(
            "Remove Student",
            icon=":material/delete:",
            key="remove_student_button",
            disabled=not roster,
        ):
            remove_student_dialog()

    else:
        st.info("No students enrolled.")

# --------------------------------------------------
# REMOVE STUDENT
# --------------------------------------------------
# --------------------------------------------------
# REMOVE STUDENT
# --------------------------------------------------

st.html("""
<style>
.st-key-remove_student_button button {
    border: 1px solid #DC2626 !important;
    background-color: transparent !important;
}

.st-key-remove_student_button button p,
.st-key-remove_student_button button span {
    color: #DC2626 !important;
}

.st-key-remove_student_button button:hover {
    background-color: #FEE2E2 !important;
}
</style>
""")







if st.session_state.pop(
    f"student_removed_{teaching_id}", False
):
    st.success("Student removed successfully!", icon="✅")

# --------------------------------------------------
# ADD STUDENTS
# --------------------------------------------------
add_student_col, add_meeting_col = st.columns(2)
@st.fragment
def live_student_add_search(teaching_id, teacher_id):
    #Save search results in sessions storage
    for key in ["add_first_name", "add_middle_name", "add_last_name"]:
        if key not in st.session_state:
            st.session_state[key] = ""

    #Function to handle submission
    def clear_inputs():
        st.session_state.add_first_name = ""
        st.session_state.add_middle_name = ""
        st.session_state.add_last_name = ""

    def handle_enroll(f_name, l_name, m_name=""):
        if f_name and l_name:
            try:
                print('ENROLLING STUDENT', f_name, l_name)
                create_and_enroll_student(
                    teaching_id,
                    teacher_id,
                    f_name,
                    m_name,
                    l_name,
                )
            except ValueError as exc:
                st.error(str(exc))
    
            else:
                clear_inputs()
                st.session_state["student_added_success"] = True
                st.rerun()

    with add_student_col.expander("Add students"):

        col1, col2 = st.columns(2)

        with col1:
            first_name = st.text_input("First name", live="300ms", key="add_first_name")

        with col2:
            last_name = st.text_input("Last name", live="300ms", key="add_last_name")

        middle_name = st.text_input("Middle name (optional)", live="300ms", key="add_middle_name")

        search_parts = [p.strip() for p in (first_name, middle_name, last_name) if p.strip()]
        student_add_search = " ".join(search_parts)
        candidates = None

        if first_name.strip() or middle_name.strip() or last_name.strip():
            print(student_add_search)
            candidates = search_addable_students(teaching_id, first_name, middle_name, last_name)
        if candidates:
            st.caption("Matching existing students:")
            for student in candidates:
                with st.container(horizontal=True):
                    st.write(f"- {student['first_name']} {student['last_name']}")
                    st.button("Add Student", key=f"add_card_{student["id"]}",
                    on_click=handle_enroll,
                    args=(
                        student["first_name"],
                        student["last_name"],
                        student["middle_name"] or "",
                    ),
                    )
            
        if st.session_state.pop("student_added_success", False):
            st.success("Student added successfully!", icon="✅")

live_student_add_search(teaching_id, teacher_id)
with add_meeting_col.expander("Add a class meeting"):

    with st.form("add_class_meeting"):

        meeting_date = st.date_input(
            "Date",
            value=datetime.now(CLASS_TIMEZONE).date(),
            min_value=datetime.now(CLASS_TIMEZONE).date(),
        )

        st.write("**Start time**")

        meeting_start_time = _time_selectors(
            "add_start",
            time(0, 0),
        )

        st.write("**End time**")

        meeting_end_time = _time_selectors(
            "add_end",
            time(0, 0),
        )

        add_meeting = st.form_submit_button("Add meeting")

    if add_meeting:

        if meeting_end_time <= meeting_start_time:
            st.error( "End time must be later than start time.")
        if meeting_end_time > meeting_start_time:
            try:
                attendance_api.create_scheduled_session(
                    teaching_id,
                    meeting_date,
                    meeting_start_time,
                    meeting_end_time,
                )

            except ValueError as exc:
                st.error(str(exc))

            else:
                st.success("Class meeting added successfully!")
                st.rerun()

# --------------------------------------------------
# CLASS MEETING TABLE
# --------------------------------------------------

sessions = attendance_api.list_scheduled_sessions(teaching_id)

if not sessions:
    st.info(
        "This class has no scheduled meetings yet. "
    )
    st.stop()

sessions_by_id = {
    session["id"]: session
    for session in sessions
}

now = datetime.now(CLASS_TIMEZONE).replace(tzinfo=None)
# Remember the selected meeting for the current class.
selection_key = f"selected_meeting_{teaching_id}"

if selection_key not in st.session_state:
    st.session_state[selection_key] = None

# Clear the selection if the meeting no longer exists.
if st.session_state[selection_key] not in sessions_by_id:
    st.session_state[selection_key] = None


def toggle_meeting(session_id):
    """Select a meeting or unselect it if already selected."""

    if st.session_state[selection_key] == session_id:
        st.session_state[selection_key] = None
    else:
        st.session_state[selection_key] = session_id
# Group meetings by status for the schedule display.
# Meetings with missing end times are displayed separately.
upcoming = []
ongoing = []
completed = []
incomplete = []

for session in sessions:
    status, _ = _meeting_status(session, now)

    if status == "Upcoming":
        upcoming.append(session)
    elif status == "In progress":
        ongoing.append(session)
    elif status == "Past":
        completed.append(session)
    else:
        incomplete.append(session)
# Display upcoming meetings earliest first
# and completed meetings most recent first.
upcoming.sort(key=lambda s: (s["date"], s["start_time"]))
ongoing.sort(key=lambda s: (s["date"], s["start_time"]))
completed.sort(
    key=lambda s: (s["date"], s["start_time"]),
    reverse=True
)

with st.container(border=True):
# Schedule heading
    st.html("""
    <div style="
        background-color: #17365D;
        padding: 18px 22px;
        border-radius: 12px;
        color: #F4CF65;
        font-size: 26px;
        font-weight: 600;
    ">
        All assigned class meetings
    </div>
    """)

    # Scrollable calendar-style meeting list.
    with st.container(height=380, border=True):

        for session in upcoming + ongoing + completed + incomplete:
            _render_meeting_card(
                session,
                now,
                selection_key
            )
# Display details only when a meeting is selected.
scheduled_id = st.session_state[selection_key]

if scheduled_id is None:
    st.stop()

selected_session = sessions_by_id[scheduled_id]

meeting_status, _ = _meeting_status(
    selected_session,
    now
)



# --------------------------------------------------
# EDIT OR CANCEL UPCOMING MEETING
# --------------------------------------------------

if meeting_status == "Upcoming":

    with st.expander("Edit existing class meeting"):

        with st.form(f"edit_class_meeting_{scheduled_id}"):

            new_date = st.date_input(
                "Meeting Date",
                value=date.fromisoformat(
                    selected_session["date"]
                ),
                min_value=datetime.now(CLASS_TIMEZONE).date(),
            )

            st.write("**Meeting Start Time**")

            new_start_time = _time_selectors(
                f"edit_start_{scheduled_id}",
                time.fromisoformat(
                    selected_session["start_time"]
                ),
            )

            st.write("**Meeting End Time**")

            existing_end = (
                time.fromisoformat(selected_session["end_time"])
                if selected_session["end_time"]
                else time(9, 15)
            )

            new_end_time = _time_selectors(
                f"edit_end_{scheduled_id}",
                existing_end,
            )

            save_meeting = st.form_submit_button(
                "Save meeting changes"
            )

        if save_meeting:
            try:
                attendance_api.update_scheduled_session(
                    scheduled_id,
                    new_date,
                    new_start_time,
                    new_end_time,
                )

            except ValueError as exc:
                st.error(str(exc))

            else:
                st.success("Class meeting updated!")
                st.rerun()


    if st.button(
        "Delete Selected Meeting",
        key=f"delete_meeting_{scheduled_id}",
        type="secondary",
    ):
        try:
            attendance_api.cancel_scheduled_session(scheduled_id)
        except ValueError as exc:
            st.error(str(exc))
        else:
            st.success("Meeting removed successfully!")
            st.rerun()

elif meeting_status == "In progress":

    st.info(
        "This meeting is currently in progress. "
        "Its date and time cannot be changed."
    )
# --------------------------------------------------
# ATTENDANCE SUMMARY
# --------------------------------------------------

attendance_api.finalize_meeting_attendance(scheduled_id)

students = attendance_api.list_students_for_session(
    teaching_id,
    scheduled_id,
)
if meeting_status in ("In progress", "Past"):
    st.subheader("Attendance Summary")

    present = sum(
        r["attendance_status"] == "Present"
        for r in students
    )

    absent = sum(
        r["attendance_status"] == "Absent"
        for r in students
    )

    not_recorded = sum(
        r["attendance_status"] == "Not recorded"
        for r in students
    )



    total = len(students)

    present_pct = present / total * 100 if total else 0
    absent_pct = absent / total * 100 if total else 0
    not_recorded_pct = not_recorded / total * 100 if total else 0

    st.html(f"""
    <div style="
           background-color: #FFFFFF;
           border: 1px solid #D5CEBB;
           border-radius: 12px;
           padding: 18px 24px;
    ">
        <div style="
            display: flex;
            justify-content: space-around;
            text-align: center;
            gap: 16px;
        ">
            <div style="color: #218644;">
                <div style="font-size: 32px;">✓</div>
                <div style="font-size: 30px; font-weight: bold;">
                    {present}
                </div>
                <div>Present</div>
            </div>

            <div style="color: #DC2626;">
                <div style="font-size: 32px;">✕</div>
                <div style="font-size: 30px; font-weight: bold;">
                    {absent}
                </div>
                <div>Absent</div>
            </div>

            <div style="color: #A67C00;">
                <div style="font-size: 32px;">◷</div>
                <div style="font-size: 30px; font-weight: bold;">
                    {not_recorded}
                </div>
                <div>Not recorded</div>
            </div>
        </div>

        <div style="
            display: flex;
            height: 9px;
            border-radius: 8px;
            overflow: hidden;
            background: #E0E0E0;
            margin-top: 20px;
        ">
            <div style="width: {present_pct}%; background: #218644;"></div>
            <div style="width: {absent_pct}%; background: #DC2626;"></div>
            <div style="width: {not_recorded_pct}%; background: #D4A017;"></div>
        </div>

        <div style="
            text-align: center;
            color: #596B80;
            font-size: 14px;
            margin-top: 10px;
        ">
            {total} students for this meeting
        </div>
    </div>
    """)

# --------------------------------------------------
# EXIT SLIP QUESTION
# --------------------------------------------------
if meeting_status in ("Upcoming", "In progress"):
    with st.expander("Exit Slip Question"):

        current_question = get_meeting_question(scheduled_id)
        existing_responses = list_teacher_responses(
            user["id"], scheduled_id
        )

        question_locked = bool(existing_responses)

        if question_locked:
            st.info(
                "The exit slip question cannot be changed "
                "because students have already submitted responses."
            )
        with st.form(f"question_form_{scheduled_id}"):

            new_question = st.text_input(
                "Question students answer when they check in",
                value="" if current_question == DEFAULT_QUESTION
                else current_question,
                placeholder=DEFAULT_QUESTION,
                max_chars=MAX_QUESTION_LENGTH,
                key=f"question_input_{scheduled_id}",
                disabled=question_locked,
            )

            st.caption("Leave it empty to use the default question.")

            save_question = st.form_submit_button("Save question", disabled=question_locked, )

        if save_question:
            try:
                set_meeting_question(
                    user["id"],
                    scheduled_id,
                    new_question,
                )

            except ValueError as e:
                st.error(str(e))

            else:
                st.success(
                    "Question saved. Students will see it "
                    "when they check in."
                )


if meeting_status in ("In progress", "Past"):

    st.html("""
    <style>
    .st-key-exit_slip_responses [data-testid="stExpander"] details {
        border: 2px solid #DC2626 !important;
        border-radius: 12px;
    }
    </style>
    """)

    with st.container(key="exit_slip_responses"), st.expander("Exit Slip Responses"):

        responses = list_teacher_responses(
            user["id"], scheduled_id
        )

        st.write(f"Total submissions: {len(responses)}")

        if st.toggle(
            "Show submitted responses",
            key=f"show_resp_{scheduled_id}",
        ):
            for index, response in enumerate(responses, start=1):
                with st.container(border=True):
                    st.markdown(f"**Response {index}**")
                    st.write("Question:", response["question"])
                    st.write("Answer:", response["answer"])

        if meeting_status == "Past":

            st.divider()
            st.subheader("AI Summary")

            st.caption(
                "Responses are sent to the configured AI service "
                "only when you click the button."
            )

            summary_key = f"exit_slip_summary_{user['id']}_{scheduled_id}"

            snapshot = tuple(
                (r["id"], r["question"], r["answer"], r["submitted_at"])
                for r in responses
            )

            saved_summary = st.session_state.get(summary_key)

            if st.button(
                "Generate AI summary",
                disabled=not responses,
                key=f"generate_summary_{scheduled_id}",
            ):
                try:
                    with st.spinner("Summarizing student responses..."):
                        summary = summarize_responses(responses)

                except RequestException:
                    st.error("The AI service could not complete the request.")

                except (ValueError, KeyError, IndexError, TypeError):
                    st.error("Check the server's AI configuration.")

                else:
                    saved_summary = {
                        "text": summary,
                        "snapshot": snapshot,
                    }
                    st.session_state[summary_key] = saved_summary

            if saved_summary:
                if saved_summary["snapshot"] != snapshot:
                    st.info(
                        "Responses have changed. Generate a new summary."
                    )

                st.markdown(saved_summary["text"])
                st.caption("AI-generated. Review against original responses.")

            elif not responses:
                st.info("No responses have been submitted yet.")
# Only completed meetings can have their attendance edited.
# This prevents changes while students can still check in.
if meeting_status != "Past":
    st.stop()
# No blue message for past meetings.


# --------------------------------------------------
# STUDENT ATTENDANCE EDITOR
# --------------------------------------------------

st.subheader("Attendance Record")

st.markdown(
    f"{selected_session['date']} · "
    f"{_format_time(selected_session['start_time'])}–"
    f"{_format_time(selected_session['end_time'])}"
)

if not students:
    st.info(
        "There are no students enrolled in this class offering."
    )
    st.stop()

state_key = _initialize_attendance_state(
    students,
    selected_session,
    scheduled_id,
)

attendance_data = st.session_state[state_key]
# Refresh unrecorded attendance from the database.
for student in students:
    student_id = student["student_id"]
    student_data = attendance_data[student_id]

    if student_data["status"] in (None, "Not recorded"):
        if student["attendance_status"] in ("Present", "Absent"):
            student_data["status"] = student["attendance_status"]

            widget_key = f"status_{scheduled_id}_{student_id}"
            st.session_state[widget_key] = student["attendance_status"]
meeting_date = date.fromisoformat(
    selected_session["date"]
)

# Search for students by first or last name.
search = st.text_input(
    "Search for a student",
    placeholder="Enter student name...",
    key=f"student_search_{scheduled_id}",
).strip().lower()

# Preserve attendance changes when filtering students.
def update_student_status(student_id, widget_key):
    attendance_data[student_id]["status"] = (
        st.session_state[widget_key]
    )


def render_student_records(student_list):
    """Display editable attendance records."""

    with st.container(height=400, border=True):

        for student in student_list:
            student_id = student["student_id"]
            student_data = attendance_data[student_id]

            student_name = (
                f"{student['first_name']} "
                f"{student['last_name']}"
            )

            with st.container(border=True):

                name_col, status_col = st.columns(
                    [3, 1],
                    vertical_alignment="center"
                )

                with name_col:
                    st.markdown(f"**{student_name}**")

                with status_col:
                    attendance_options = ["Present", "Absent"]
                    current_status = student_data["status"]

                    widget_key = (
                        f"status_{scheduled_id}_{student_id}"
                    )

                    st.selectbox(
                        "Student Attendance",
                        label_visibility="collapsed",
                        options=attendance_options,
                        index=(
                            attendance_options.index(current_status)
                            if current_status in attendance_options
                            else None
                        ),
                        placeholder="Not recorded",
                        key=widget_key,
                        on_change=update_student_status,
                        args=(student_id, widget_key),
                    )


# Display matching students when searching.
if search:
    matching_students = [
        student for student in students
        if search in (
            f"{student['first_name']} "
            f"{student['last_name']}"
        ).lower()
    ]

    if matching_students:
        st.caption(
            f"{len(matching_students)} matching student(s)"
        )

        render_student_records(matching_students)

    else:
        st.info("No matching students found.")

# Otherwise, display the collapsible full student list.
else:
    with st.expander(
        f"All Student Attendance Records ({len(students)})",
        expanded=False,
    ):
        render_student_records(students)
# --------------------------------------------------
# SAVE ATTENDANCE
# --------------------------------------------------

st.caption(
    f"{len(students)} enrolled student(s)"
)
if st.session_state.pop("attendance_saved_success", False):
    st.success("Attendance successfully saved!", icon="✅")
if st.button(
    "Save Attendance",
    type="primary",
    width="stretch",

):


    records = []

    for student in students:

        student_id = student["student_id"]
        student_data = attendance_data[student_id]
        # Skip students whose attendance has not changed.
        if student_data["status"] == student["attendance_status"]:
            continue
        check_in_datetime = datetime.combine(
            student_data["date"],
            student_data["time"],
        )

        records.append(
            {
                "student_id": int(student_id),
                "attendance_status": student_data["status"] or "Not recorded",
                "check_in_time": check_in_datetime.isoformat(
                    sep=" ",
                    timespec="minutes",
                ),
            }
        )

    try:
        attendance_api.save_attendance_records(
            scheduled_id,
            records,
        )

    except ValueError as exc:
        st.error(str(exc))

    else:
        # Reload saved attendance from the database.
        del st.session_state[state_key]

        st.session_state["attendance_saved_success"] = True


        st.rerun()
