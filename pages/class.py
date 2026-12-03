import streamlit as st
from src.passwords import require_role
from api.courses import get_classes
from api.courses import get_class_roster, get_teacher_id, get_teaching_section, search_addable_students, add_students_to_section
from api.attendance_api  import ( create_scheduled_session, list_scheduled_sessions, list_students_for_session, finalize_meeting_attendance)

from datetime import time, datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo
from src.sidebar import sidebar
from api.roster_api import add_roster_students, get_join_code, parse_roster, turn_off_join_link
from api.exit_slip_api import (
    DEFAULT_QUESTION,
    MAX_QUESTION_LENGTH,
    get_meeting_question,
    list_teacher_responses,
    set_meeting_question,
)
from src.ai_summary import summarize_responses
from requests import RequestException
from src.style import setup_page

CLASS_TIMEZONE = ZoneInfo("America/New_York")
# Require teacher permissions
user = require_role(["TEACHER"])
sidebar()

setup_page("Class Overview", gradient=False)

#Ensure user is a teacher
teacher_id = get_teacher_id(user["id"])
if teacher_id is None:
    st.error("This account is not a teacher.")
    st.stop()

# Read and validate the section from the URL
raw_id = st.query_params.get("teachingID")
section = None
if raw_id and raw_id.isdigit():
    teaching_id = int(raw_id)
    section = get_teaching_section(teaching_id, teacher_id)

if section is None:
    st.error("No class in URL, or you don't teach this section.")
    st.stop()



# Header
st.header(section["name"])
st.caption(f"{section['course_id']} · {section['semester']} {section['year']}")

# Show the result of the last action (set before st.rerun()), then forget it
flash = st.session_state.pop("flash", None)
if flash:
    st.success(flash)

# Invite link: students open it, sign up or log in, and are enrolled automatically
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
            st.session_state["flash"] = "Made a new invite link. The old one no longer works."
            st.rerun()
        if off_col.button("Turn off link"):
            turn_off_join_link(user["id"], teaching_id)
            st.session_state["flash"] = "Invite link turned off."
            st.rerun()
    else:
        st.caption("Create a link your students can use to join this class themselves.")
        if st.button("Create invite link", type="primary"):
            get_join_code(user["id"], teaching_id)
            st.rerun()

# Roster
roster = get_class_roster(teaching_id)
with st.expander("Roster", expanded=True):
    if roster:
        for student in roster:
            waiting = "" if student["active"] else " · not signed up yet"
            st.write(f"{student['first_name']} {student['last_name']}{waiting}")
    else:
        st.info("No students enrolled.")

#Add Students to the class
with st.expander("Add students"):
    search = st.text_input("Search by name", key="add_student_search")
    candidates = search_addable_students(teaching_id, search)
    by_id = {s["id"]: s for s in candidates}

    def stu_label(student):
        return f"{by_id[student]['first_name']} {by_id[student]['last_name']}"

    picked = st.multiselect(
        "Students to add",
        options=list(by_id),
        format_func=stu_label,
        key="add_student_pick",
    )
    if len(candidates) == 25:
        st.caption("Showing the first 25 matches. Type more to narrow the search.")

    if st.button("Add selected", disabled=not picked):
        count = add_students_to_section(teaching_id, picked)
        st.session_state.pop("add_student_pick", None)
        st.session_state.pop("add_student_search", None)
        st.session_state["flash"] = f"Added {count} student{'s' if count != 1 else ''}."
        st.rerun()

    st.divider()
    st.markdown("**Add by email**")
    st.caption(
        "One student per line, e.g. `Lelouch Lamperouge, llamper1@kent.edu`. "
        "Students who haven't signed up yet are linked when they sign up with that email."
    )
    roster_text = st.text_area("Names and emails", key="roster_text", height=150)
    if st.button("Add to roster"):
        students, problems = parse_roster(roster_text)
        for problem in problems:
            st.warning(f"Skipped: {problem}")
        if students:
            try:
                counts = add_roster_students(user["id"], teaching_id, students)
            except ValueError as e:
                st.error(str(e))
            else:
                message = f"Added {counts['enrolled']} to the roster"
                if counts["already_enrolled"]:
                    message += f", {counts['already_enrolled']} already enrolled"
                if counts["linked"]:
                    message += f", {counts['linked']} linked to an existing account"
                if problems:
                    st.success(message + ".")
                else:
                    st.session_state.pop("roster_text", None)
                    st.session_state["flash"] = message + "."
                    st.rerun()

#Get Attendance Information from all scheduled groups of the class
scheduled_sessions = list_scheduled_sessions(teaching_id)
with st.expander("Scheduled Sessions"):
    if scheduled_sessions:
        session_options = {session["id"]: session for session in scheduled_sessions}
        #Format Function for session labels
        def section_labels(session_id):
            s = session_options[session_id]
            end = f" - {s['end_time']}" if s["end_time"] else ""
            return f"{s['date']}  {s['start_time']}{end}"

        selected_session = st.selectbox("Select a Session", list(session_options), format_func=section_labels)
        try:
            finalize_meeting_attendance(selected_session)
            students = list_students_for_session(teaching_id, selected_session)
        except ValueError as e:
            st.error(str(e))
        else:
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

            col1, col2, col3 = st.columns(3)

            col1.metric("Present", present)
            col2.metric("Absent", absent)
            col3.metric("Not recorded", not_recorded)

            st.caption(f"Total enrolled students: {len(students)}")
            st.dataframe(
                [
                    {
                        "Student": f"{r['first_name']} {r['last_name']}",
                        "Status": r["attendance_status"],
                        "Check-in": r["check_in_time"] or "",
                    }
                    for r in students
                ],
                hide_index=True,
            )
        st.subheader("Exit Slip Question")
        current_question = get_meeting_question(selected_session)
        with st.form(f"question_form_{selected_session}"):
            new_question = st.text_input(
                "Question students answer when they check in",
                value="" if current_question == DEFAULT_QUESTION else current_question,
                placeholder=DEFAULT_QUESTION,
                max_chars=MAX_QUESTION_LENGTH,
                key=f"question_input_{selected_session}",
            )
            st.caption("Leave it empty to use the default question.")
            save_question = st.form_submit_button("Save question")
        if save_question:
            try:
                set_meeting_question(user["id"], selected_session, new_question)
            except ValueError as e:
                st.error(str(e))
            else:
                st.success("Question saved. Students will see it when they check in.")
                
        st.subheader("Exit Slip Responses")
        responses = list_teacher_responses(user["id"], selected_session)
        st.write(f"Total submissions: {len(responses)}")
        if st.toggle("Show submitted responses", key=f"show_resp_{selected_session}"):
            for index, response in enumerate(responses, start=1):
                st.markdown(f"**Response {index}**")
                st.write("Question:", response["question"])
                st.write("Answer:", response["answer"])

        st.subheader("AI Summary")
        st.caption("Generate a summary when you need it. Responses are sent to the configured AI service only when you click the button.")
        summary_key = f"exit_slip_summary_{user['id']}_{selected_session}"
        snapshot = tuple((r["id"], r["question"], r["answer"], r["submitted_at"]) for r in responses)
        saved_summary = st.session_state.get(summary_key)
        if st.button("Generate AI summary", disabled=not responses, key=f"generate_summary_{selected_session}"):
            try:
                with st.spinner("Summarizing student responses..."):
                    summary = summarize_responses(responses)
            except RequestException:
                st.error("The AI service could not complete the request. Please try again.")
            except (ValueError, KeyError, IndexError, TypeError):
                st.error("Could not generate a summary. Check the server's AI configuration and try again.")
            else:
                saved_summary = {"text": summary, "snapshot": snapshot}
                st.session_state[summary_key] = saved_summary
        if saved_summary:
            if saved_summary["snapshot"] != snapshot:
                st.info("Responses have changed. Generate a new summary to include the latest submissions.")
            st.markdown(saved_summary["text"])
            st.caption("AI-generated from the submissions available when requested. Review against the original responses.")
        elif not responses:
            st.info("No responses have been submitted yet.")
    else:
        st.info("No scheduled meetings.")
            
                

# Add a meeting
with st.expander("Add a class meeting"):
    with st.form("add_class_meeting"):
        meeting_date = st.date_input("Date", value=datetime.now(CLASS_TIMEZONE).date())
        col1, col2 = st.columns(2)

        with col1:
            meeting_start = st.time_input("Start time", value=time(8, 0))
        with col2:
            meeting_end = st.time_input("End time",value=time(9, 0))
        st.caption(
            "Students who have not checked in will be "
            "marked Absent 15 minutes after the meeting ends."
        )
        add_meeting = st.form_submit_button("Add meeting")
    if add_meeting:
        if meeting_end <= meeting_start:
            st.error("End time must be after start time.")
        else:
            try:
                created = create_scheduled_session(
                    teaching_id,
                    meeting_date,
                    meeting_start,
                    meeting_end
                )

                if created:
                    st.success("Class meeting added.")
                else:
                    st.error("Could not add the meeting.")

            except ValueError as e:
                st.error(str(e))