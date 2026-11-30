import streamlit, pandas
from datetime import time, datetime, timedelta, date
from api import attendance_api
from src.passwords import require_login
from src.sidebar import sidebar
from src.database import get_connection
from src.style import setup_page

# Must run before any other Streamlit call (including require_login and sidebar)
setup_page("Import Attendance", layout="wide", gradient=False)

#require Login
require_login()
sidebar()

### Notes & other information
# Stages of processing user file
    # Stage 1 - Getting data for processing
        # Retrieve the character(s) that marks a student as present
        # Retrieve the character(s) that marks a student as absent
        # Get date location(s)
        # Get name location(s)
    # Stage 2 - Display data for user to confirm/modify
        # Allow user to specify how data is stored
            # Ex: How is a name stored? What order? Is there a delimiter? Multiple rows?
    # Stage 3 - Load into database
# Actions should always be reversable

### TODO
# Add time as importable option
# Error catching for stage 3 needs improved
# Stage 3 has no way to deal with multiple matches, so it just picks one. FIX THIS
# Stage 3 add better defaults for handling date
# Stage 3 add failsafe for database connection
# Fix order of bitwiseFlag
# Make the initialization of the session_state able to be activated by flag. So you can reset for next import

# Local Variables (Accessable across entire file)
# Streamlit forgets on each pass of the script unless you use st.session_state
if "import_bitwiseFlag" not in streamlit.session_state:
    streamlit.session_state.import_spreadsheet = pandas.DataFrame()
    streamlit.session_state.import_presentString = pandas.DataFrame() # Character(s) that marks student as present
    streamlit.session_state.import_absentString = pandas.DataFrame() # Character(s) that marks student as absent
    streamlit.session_state.import_dateRange = pandas.DataFrame() # Stores the cell range that contains dates
    streamlit.session_state.import_nameRange = pandas.DataFrame() # Stores the cell range that contains names
    streamlit.session_state.import_selectionData = pandas.DataFrame() # A tmp holder for dataframe selection
    streamlit.session_state.import_nameFormatOrder = [] # Holds format of names
    streamlit.session_state.import_dateFormatOrder = [] # Holds format of names
    streamlit.session_state.import_formatSkipper = ""
    streamlit.session_state.import_classId = 0
    streamlit.session_state.import_bitwiseFlag = 0
    streamlit.session_state.import_start_time = time(9, 0)
    streamlit.session_state.import_end_time = time(10, 0)
    streamlit.session_state.import_time_mode = "Use times from spreadsheet"
    streamlit.session_state.import_time_overrides = {}
    streamlit.session_state.import_date_format = "MM-DD-YYYY"
# This is no longer ordered nicely
# 0 = Whether a file has been uploaded
# 1 = Import is XLSX
# 2 = Import is CSV
# 3 = Import is ODS
# 4 = Stage 1
# 5 = Date(s) Location exists
# 6 = Name(s) Location exists
# 7 = Present String exists
# 8 = Absent String exists
# 9 = Valid combination of 5-8
# 10 = Stage 2
# 11 = Valid formatting
# 12 = Database has classes/courses
# 13 = Seen '{'
# 14 = Format skipper active
# 15 = Format skipper end
# 16 = Stage 3
# 20 = Import to database successful
#  = User confirmed data


# Local Variable Alias
spreadsheet = streamlit.session_state.import_spreadsheet
presentString = streamlit.session_state.import_presentString
absentString = streamlit.session_state.import_absentString
dateRange: pandas.DataFrame = streamlit.session_state.import_dateRange
nameRange: pandas.DataFrame = streamlit.session_state.import_nameRange
bitwiseFlag = streamlit.session_state.import_bitwiseFlag
selectionData = streamlit.session_state.import_selectionData
nameFormatOrder = streamlit.session_state.import_nameFormatOrder
dateFormatOrder = streamlit.session_state.import_dateFormatOrder
formatSkipper = streamlit.session_state.import_formatSkipper
classId = streamlit.session_state.import_classId


### Helper functions
def _format_time(value):
    """Display stored times in 12-hour format."""
    if not value:
        return "Not set"

    return time.fromisoformat(str(value)).strftime("%I:%M %p")

def _time_selectors(prefix, default):
    """Display time using Hour, Minute, and AM/PM selectors."""

    hour_12 = default.hour % 12 or 12
    period = "AM" if default.hour < 12 else "PM"

    hour_col, minute_col, period_col = streamlit.columns(3)

    with hour_col:
        hour = streamlit.selectbox(
            "Hour",
            options=list(range(1, 13)),
            index=hour_12 - 1,
            key=f"{prefix}_hour",
        )

    with minute_col:
        minute = streamlit.selectbox(
            "Minute",
            options=list(range(60)),
            index=default.minute,
            format_func=lambda value: f"{value:02d}",
            key=f"{prefix}_minute",
        )

    with period_col:
        selected_period = streamlit.selectbox(
            "AM / PM",
            options=["AM", "PM"],
            index=0 if period == "AM" else 1,
            key=f"{prefix}_period",
        )

    # Convert the selected time into a Python time object.
    hour_24 = hour % 12

    if selected_period == "PM":
        hour_24 += 12

    return time(hour_24, minute)

def parse_import_date(value, date_format):
    """Read meeting dates using the format entered by the professor."""
    if pandas.isna(value):
        raise ValueError("A meeting date is missing.")

    if isinstance(value, (pandas.Timestamp, datetime)):
        return value.date().isoformat()

    if isinstance(value, date):
        return value.isoformat()

    import re

    pattern = str(date_format).strip().upper()

    if not pattern:
        raise ValueError("Enter a date format, such as MM-DD-YYYY.")

    parts = [
        part for part in re.split(r"(YYYY|MM|DD)", pattern)
        if part
    ]

    date_parts = [
        part for part in parts
        if part in ("YYYY", "MM", "DD")
    ]

    if sorted(date_parts) != ["DD", "MM", "YYYY"]:
        raise ValueError(
            "Invalid date format. Use something like MM-DD-YYYY."
        )

    if any(
        part not in ("YYYY", "MM", "DD")
        and any(character.isalnum() for character in part)
        for part in parts
    ):
        raise ValueError("Invalid date format.")

    directives = {
        "YYYY": "%Y",
        "MM": "%m",
        "DD": "%d",
    }

    python_format = "".join(
        directives.get(part, part) for part in parts
    )

    text = str(value).strip()

    try:
        parsed = datetime.strptime(text, python_format).date()

        # Require the exact format, including separators.
        if parsed.strftime(python_format) != text:
            raise ValueError()

        return parsed.isoformat()

    except ValueError:
        raise ValueError(
            f"Meeting date '{text}' does not match '{pattern}'. "
            "Check the Date formatting field."
        ) from None

def parse_import_time(value):
    """Convert spreadsheet time values into Python time objects."""
    if pandas.isna(value):
        raise ValueError("A meeting time is missing.")

    if isinstance(value, datetime):
        return value.time().replace(microsecond=0)

    if isinstance(value, time):
        return value.replace(microsecond=0)

    # Excel may store time as a fraction of one day.
    if isinstance(value, (int, float)) and 0 <= value < 1:
        seconds = round(value * 86400) % 86400
        return (datetime.min + timedelta(seconds=seconds)).time()

    text = str(value).strip()

    for fmt in ("%H:%M:%S", "%H:%M", "%I:%M %p", "%I %p"):
        try:
            return datetime.strptime(text, fmt).time()
        except ValueError:
            pass

    raise ValueError(f"Invalid meeting time: {value}")


def detect_meeting_time_columns(dataframe):
    """Find likely start/end columns by their headings."""
    start_column = None
    end_column = None

    for column in dataframe.columns:
        heading = str(column).lower().replace("_", " ").strip()

        if any(word in heading for word in (
            "start time", "class start", "meeting start",
            "begins", "begin time"
        )):
            start_column = column

        if any(word in heading for word in (
            "end time", "class end", "meeting end",
            "finish time", "ends"
        )):
            end_column = column

    return start_column, end_column

# Saves local variables back into streamlit session_state
def save():
    streamlit.session_state.import_spreadsheet = spreadsheet
    streamlit.session_state.import_presentString = presentString
    streamlit.session_state.import_absentString = absentString
    streamlit.session_state.import_dateRange = dateRange
    streamlit.session_state.import_nameRange = nameRange
    streamlit.session_state.import_bitwiseFlag = bitwiseFlag
    streamlit.session_state.import_selectionData = selectionData
    streamlit.session_state.import_nameFormatOrder = nameFormatOrder
    streamlit.session_state.import_dateFormatOrder = dateFormatOrder
    streamlit.session_state.import_formatSkipper = formatSkipper
    streamlit.session_state.import_classId = classId
# Runs save, then reloads the page
def update():
    save()
    streamlit.rerun()
# Moves bitwiseFlag/state back based on current stage/state
def back():
    global bitwiseFlag
    if bitwiseFlag & (1 << 4): # Stage 1 -> Stage 0
        bitwiseFlag = 0
        del (streamlit.session_state.import_dataframe, streamlit.session_state.import_spreadsheet,
             streamlit.session_state.import_dateRange, streamlit.session_state.import_nameRange,
             streamlit.session_state.import_presentString, streamlit.session_state.import_absentString)
    elif bitwiseFlag & (1 << 10): # Stage 2 -> Stage 1
        del (streamlit.session_state.import_nameFormatOrder, streamlit.session_state.import_dateFormatOrder)
        bitwiseFlag &= ~((1<<5)|(1<<6)|(1<<7)|(1<<8)|(1<<9)|(1<<10)) # Pos 5-10 are set to 0,
        bitwiseFlag |= (1 << 4)
    elif bitwiseFlag & (1<<16): # Stage 3 -> Stage 2
        if bitwiseFlag & (1<<20):
            bitwiseFlag = 0
            nameFormatOrder = [] # Clears list
            dateFormatOrder = [] # Clears list
            update()
        bitwiseFlag &= ~((1<<16)|(1<<20))
        bitwiseFlag |= (1 << 10)
    update()
# Captures selection from import_dataframe
def captureDataSelection():
    global selectionData
    selectionData = streamlit.session_state.import_dataframe
    update()
# Checks if cells are in a the same column or row
#
# Args:
#     cells (pandas.Series): Cells to check
#
# Returns:
#     bool: Were all cells found in the same row or column?
def checkCellsInSame(cells): #if a professor accidentally selects one date cell instead of the entire Date column:
    cells = cells.dropna()#error message prints: "Date Range is a single cell when it should be a range."
    if cells.dropna().empty:
        return False
    first_cell = cells.iloc[0] #
    same_row = all(
        cell[0] == first_cell[0] for cell in cells
    )
    same_column = all(
        cell[1] == first_cell[1] for cell in cells
    )

    return same_row or same_column

### Real code (Congrats! You survived)
if not (bitwiseFlag & 1): # If file hasn't been uploaded
    streamlit.header("Test file upload")
    file = streamlit.file_uploader("Select file", accept_multiple_files=False, type=["csv", "ods", "xlsx"])
    classlist = attendance_api.list_class_offerings()
    if classlist:
        bitwiseFlag |= (1<<12)
        # Grabbing teaching_id from classlist
        classlist_by_id = {c["teaching_id"]: f'{c["class_name"]} ({c["semester"]} {c["year"]})' for c in classlist}
        streamlit.session_state.import_classId = streamlit.selectbox("Class", options=list(classlist_by_id), format_func=lambda format:classlist_by_id[format])
    else:
        streamlit.warning("No classes available. Please create a class first before importing attendance records")

    if streamlit.button("Upload", type="primary"):
        if file is None:
            streamlit.error("Error: No upload")
            bitwiseFlag &= ~(1 | 2 | 4 | 8) # Sets 0,1,2,3 to 0
        elif not bitwiseFlag & (1<<12):
            streamlit.error("Error: No classes available")
            bitwiseFlag &= ~(1 | 2 | 4 | 8) # Sets 0,1,2,3 to 0
        else:
            streamlit.success("Upload: Success")
            user_file_ext = file.name.split('.')[-1].lower()
            print(f"streamlit file: {file.name}\nstreamlit file ext: {user_file_ext}")
            if 'xlsx' in user_file_ext:
                spreadsheet = pandas.read_excel(file) # Requires openpyxl installed
                bitwiseFlag |= (1 << 0) | (1 << 1) # Received XLSX
            elif 'csv' in user_file_ext:
                spreadsheet = pandas.read_csv(file)
                bitwiseFlag |= (1 << 0) | (1 << 2) # Received CSV
            elif 'ods' in user_file_ext:
                spreadsheet = pandas.read_excel(file, engine="odf") # Requies odfpy installed
                bitwiseFlag |= (1 << 0) | (1 << 3) # Received ODS
            else:
                print(f"\nAcceptable document types: csv, ods, xlsx\nUnknown document type: {user_file_ext}\nBitwise: {bin(bitwiseFlag)}")
                streamlit.error(f"\nAcceptable document types: csv, ods, xlsx\nUnknown document type: {user_file_ext}")
                bitwiseFlag &= ~(2 | 4 | 8) # Resets file type flags to 0
            bitwiseFlag |= (1 << 4) # Starts stage 1 - Get user input for data processing
            update()


elif bitwiseFlag & (1 << 4): # Stage 1 - Select data from spreadsheet and put it in usable format
    inputDefaultText = "Select values from the spreadsheet above"
    streamlit.write("Now we need your help! Select cells in the spreadsheet. When the selection matches an option below, hit Set to lock it in.")
    streamlit.dataframe(spreadsheet, key="import_dataframe", on_select=captureDataSelection, selection_mode=["multi-cell", "multi-column", "multi-row"])

    with streamlit.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="bottom", key="card_dates"):
        # If dateRange has been set, display it
        streamlit.session_state["dateRangeBox"] = dateRange.to_string() if bitwiseFlag & (1 << 5) else inputDefaultText
        dateRangeBox = streamlit.text_input(label="Provide the range of cells that contain the date", key="dateRangeBox", disabled=True)
        if streamlit.button("Set", key="setDatesButton", type="primary"): # Set dateRange
            dateRange = pandas.DataFrame({
                "rows": pandas.Series(selectionData.selection["rows"]),
                "columns": pandas.Series(selectionData.selection["columns"]),
                "cells": pandas.Series(selectionData.selection["cells"]),
            })
            bitwiseFlag |= (1 << 5)
            update()
        if streamlit.button("Clear", key='clearDatesButton'): # Clear dateRange
            dateRange = pandas.DataFrame()
            bitwiseFlag &= ~(1 << 5)
            update()
    with streamlit.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="bottom", key="card_names"):
        # If nameRange has been set, display it
        streamlit.session_state["nameRangeBox"] = nameRange.to_string() if bitwiseFlag & (1 << 6) else inputDefaultText
        nameRangeBox = streamlit.text_input(label="Provide the range of cells that contain student's names", key="nameRangeBox", disabled=True)
        if streamlit.button("Set", key="setNamesButton", type="primary"):
            nameRange = pandas.DataFrame({
                "rows": pandas.Series(selectionData.selection["rows"]),
                "columns": pandas.Series(selectionData.selection["columns"]),
                "cells": pandas.Series(selectionData.selection["cells"]),
            })
            bitwiseFlag |= (1 << 6)
            update()
        if streamlit.button("Clear", key='clearNamesButton'):
            nameRange = pandas.DataFrame()
            bitwiseFlag &= ~(1 << 6)
            update()
    with streamlit.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="bottom", key="card_present"):
        # If presentString has been set, display it
        streamlit.session_state["presentStringBox"] = presentString.to_string() if bitwiseFlag & (1 << 7) else inputDefaultText
        presentStringBox = streamlit.text_input(label="Text that marks students as present (Expects one cell)", key="presentStringBox", disabled=True)
        if streamlit.button("Set", key="setPresentButton", type="primary"):
            presentString = pandas.DataFrame({
                "rows": pandas.Series(selectionData.selection["rows"]),
                "columns": pandas.Series(selectionData.selection["columns"]),
                "cells": pandas.Series(selectionData.selection["cells"]),
            })
            bitwiseFlag |= (1 << 7)
            update()
        if streamlit.button("Clear", key='clearPresentButton'):
            presentString = pandas.DataFrame()
            bitwiseFlag &= ~(1 << 7)
            update()
    with streamlit.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="bottom", key="card_absent"):
        # If absentString has been set, display it
        streamlit.session_state["absentStringBox"] = absentString.to_string() if bitwiseFlag & (1 << 8) else inputDefaultText
        absentStringBox = streamlit.text_input(label="Text that marks students as absent (Expects one cell)", key="absentStringBox", disabled=True)
        if streamlit.button("Set", key="setAbsentButton", type="primary"):
            absentString = pandas.DataFrame({
                "rows": pandas.Series(selectionData.selection["rows"]),
                "columns": pandas.Series(selectionData.selection["columns"]),
                "cells": pandas.Series(selectionData.selection["cells"]),
            })
            bitwiseFlag |= (1 << 8)
            update()
        if streamlit.button("Clear", key='clearAbsentButton'):
            absentString = pandas.DataFrame()
            bitwiseFlag &= ~(1 << 8)
            update()

    with streamlit.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="bottom"):
        if streamlit.button("Back"):
            back()

        process_clicked = streamlit.button(
            "Process Data",
            type="primary"
        )

    if process_clicked:
         bitwiseFlag &= ~(1 << 9)

         # Error for bad data combinations
         required_flags = (1 << 5) | (1 << 6) | (1 << 7) | (1 << 8)

         if not (bitwiseFlag & required_flags):
             streamlit.error("Error: No selection")

         elif (bitwiseFlag & required_flags) != required_flags:
             streamlit.error(
                "Please select the dates, student names, "
                "Present marker, and Absent marker."
            )

         else:
                bitwiseFlag |= (1 << 9)

        # Error for invalid data entry
         if (bitwiseFlag & (1<<5) or bitwiseFlag & (1<<6)):
            if (("cells" in dateRange.columns and not dateRange["cells"].dropna().empty and not checkCellsInSame(dateRange["cells"])) or
                ("cells" in nameRange.columns and not nameRange["cells"].dropna().empty and not checkCellsInSame(nameRange["cells"]))
            ):
                streamlit.error("Error: Selected cells are not in the same row or column")
                bitwiseFlag &= ~(1<<9)
            if (("cells" in dateRange.columns and not dateRange["cells"].dropna().empty and (not dateRange["rows"].dropna().empty or not dateRange["columns"].dropna().empty)) or
                ("cells" in nameRange.columns and not nameRange["cells"].dropna().empty and (not nameRange["rows"].dropna().empty or not nameRange["columns"].dropna().empty))
            ):
                streamlit.error("Error: Multiple cells and rows or columns have been selected at the same time")
                bitwiseFlag &= ~(1<<9)
         if (bitwiseFlag & (1<<5)) and (not dateRange["cells"].dropna().empty and len(dateRange) == 1):
                streamlit.error("Error: Date Range is a single cell when it should be a range")
                bitwiseFlag &= ~(1<<9)
         if (bitwiseFlag & (1<<6) and (not nameRange["cells"].dropna().empty and len(nameRange) == 1)):
                streamlit.error("Error: Name Range is a single cell when it should be a range")
                bitwiseFlag &= ~(1<<9)
         if (bitwiseFlag & (1<<7) and ((not presentString["rows"].dropna().empty or not presentString["columns"].dropna().empty) or len(presentString) != 1)):
            streamlit.error("Error: The text that marks the students as present is a range when it should be a cell")
            bitwiseFlag &= ~(1<<9)
         if (bitwiseFlag & (1<<8) and ((not absentString["rows"].dropna().empty or not absentString["columns"].dropna().empty) or len(absentString) != 1)):
            streamlit.error("Error: The text that marks the students as absent is a range when it should be a cell")
            bitwiseFlag &= ~(1<<9)
         if bitwiseFlag & (1 << 9):
            bitwiseFlag ^= (1 << 4) | (1 << 10)
            update()
    save() # This save might be unnecessary, but right now it works

elif bitwiseFlag & (1 << 10): # Stage 2 - Figure out formatting
    nameFormatOrder = [] # Clears list
    dateFormatOrder = [] # Clears list
    bitwiseFlag |= (1<<11) # Sets valid formatting to true, until proven otherwise
    # Read by row, sorry I can add column support later
    # Add actual support for absentString
    streamlit.dataframe(spreadsheet)
    streamlit.write("Alright, now we have the data organized. But we aren't quite sure how to read it. Complete the prompts below to import your data.")

    nameFormat = streamlit.text_input("Name formating")
    streamlit.write("{f} - first name, {m} - middle name, {l} - last name")
    dateFormat = streamlit.text_input(
        "Date formatting",
        key="import_date_format",
        placeholder="MM-DD-YYYY",
    )

    streamlit.write("EX:MM-DD-YYYY")

# Class Meeting Schedule
    start_column, end_column = detect_meeting_time_columns(
        spreadsheet
    )

    has_time_columns = (
        start_column is not None
        and end_column is not None
        and start_column != end_column
    )

    meeting_dates = []
    meeting_date_error = None
    existing_meetings = {}
    incomplete_meetings = {}
    new_meeting_dates = []

    spreadsheet_times = {}
    spreadsheet_time_error = None

    # Extract and validate meeting dates.
    try:
        date_column = dateRange["columns"].dropna().iloc[0]
        raw_dates = spreadsheet[date_column].dropna()

        meeting_dates = sorted({
            parse_import_date(value, dateFormat)
            for value in raw_dates
        })

        if not meeting_dates:
            raise ValueError("No meeting dates were found.")

        date_example = str(raw_dates.iloc[0])
        date_example_interpreted = parse_import_date(
            raw_dates.iloc[0], dateFormat
        )

        # Retrieve meetings already stored in the database.
        scheduled_sessions = attendance_api.list_scheduled_sessions(
            streamlit.session_state.import_classId
        )

        for session in scheduled_sessions:
            meeting_day = session["date"]

            if meeting_day not in meeting_dates:
                continue

            if (meeting_day in existing_meetings or meeting_day in incomplete_meetings):
                raise ValueError(
                    f"Multiple existing meetings were found on "
                    f"{meeting_day}. The importer cannot determine "
                    "which meeting to use."
                )

            if not session["start_time"] or not session["end_time"]:
                incomplete_meetings[meeting_day] = (
                    session["start_time"],
                    session["end_time"],
                )
                continue

            existing_meetings[meeting_day] = (
                session["start_time"],
                session["end_time"],
            )

        # Only new meetings require scheduling information.
        new_meeting_dates = [
            meeting_day
            for meeting_day in meeting_dates
            if meeting_day not in existing_meetings
        ]

    except (ValueError, KeyError, IndexError, TypeError) as error:
        meeting_date_error = str(error)
        bitwiseFlag &= ~(1 << 11)
    if meeting_date_error is not None:
        if dateFormat.strip():
            streamlit.error(meeting_date_error)
        else:
            streamlit.info("Complete the date formatting first.")
    else:
        streamlit.success(
            "Meeting dates match the selected format."
        )

        streamlit.caption(
            f"Example: {date_example} → "
            f"{datetime.strptime(date_example_interpreted, '%Y-%m-%d').strftime('%B %d, %Y')}"
        )
    # Detect spreadsheet times for new meetings only.
    if (
        has_time_columns
        and meeting_date_error is None
        and new_meeting_dates
    ):
        try:
            for _, entry in spreadsheet.iterrows():
                meeting_day = parse_import_date(
                    entry[date_column], dateFormat
                )

                # Existing schedules should not be overwritten.
                if meeting_day not in new_meeting_dates:
                    continue

                if (
                    pandas.isna(entry[start_column])
                    or pandas.isna(entry[end_column])
                    or not str(entry[start_column]).strip()
                    or not str(entry[end_column]).strip()
                ):
                    continue

                starts = parse_import_time(entry[start_column])
                ends = parse_import_time(entry[end_column])

                if ends <= starts:
                    raise ValueError(
                        f"End time must be after start time "
                        f"on {meeting_day}."
                    )

                values = (
                    starts.isoformat(),
                    ends.isoformat(),
                )

                if (
                    meeting_day in spreadsheet_times
                    and spreadsheet_times[meeting_day] != values
                ):
                    raise ValueError(
                        f"Conflicting times for {meeting_day}."
                    )

                spreadsheet_times[meeting_day] = values

        except (ValueError, TypeError) as error:
            spreadsheet_time_error = str(error)
            spreadsheet_times = {}

    valid_spreadsheet_times = (
        bool(spreadsheet_times)
        and spreadsheet_time_error is None
        and meeting_date_error is None
    )
    with streamlit.container(border=True):
        streamlit.markdown(
            "<h2 style='text-align:center;'>"
            "Dataset Start and End Time Editor</h2>",
            unsafe_allow_html=True,
        )
        if meeting_date_error is None:
            # Show existing meetings and their stored times.
            if existing_meetings:
                streamlit.success(
                    f"{len(existing_meetings)} existing meeting(s) "
                    "detected. Their scheduled times will be reused."
                )

                streamlit.dataframe(
                    [
                        {
                            "Meeting date": meeting_day,
                            "Starts": _format_time(times[0]),
                            "Ends": _format_time(times[1]),
                        }
                        for meeting_day, times
                        in sorted(existing_meetings.items())
                    ],
                    hide_index=True,
                )
            if incomplete_meetings:
                streamlit.warning(
                    f"{len(incomplete_meetings)} existing meeting(s) "
                    "have incomplete schedules. Please assign "
                    "their start and end times below."
                )
            if not new_meeting_dates:
                streamlit.info(
                    "All meeting dates already have schedules. "
                    "No additional meeting times are required."
                )

            else:

                if valid_spreadsheet_times:
                    streamlit.success(
                        f"Spreadsheet times detected for "
                        f"{len(spreadsheet_times)} meeting(s)."
                    )

                    streamlit.dataframe(
                        [
                            {
                                "Meeting date": meeting_day,
                                "Starts":_format_time(times[0]),
                                "Ends": _format_time(times[1]),
                            }
                            for meeting_day, times
                            in sorted(spreadsheet_times.items())
                        ],
                        hide_index=True,
                    )

                    if streamlit.session_state.import_time_mode not in (
                        "Use times from spreadsheet",
                        "Same times for all meetings",
                    ):
                        streamlit.session_state.import_time_mode = (
                            "Use times from spreadsheet"
                        )

                    mode = streamlit.radio(
                        "How should meeting times be handled?",
                        [
                            "Use times from spreadsheet",
                            "Same times for all meetings",
                        ],
                        key="import_time_mode",
                    )

                else:
                    if spreadsheet_time_error:
                        streamlit.warning(
                            "Spreadsheet times could not be used: "
                            f"{spreadsheet_time_error}"
                        )
                    else:
                        streamlit.info(
                            "No usable meeting times detected. "
                            "Please provide meeting times."
                        )

                    mode = "Same times for all meetings"

                    streamlit.session_state.import_time_mode = mode

                # Determine which meetings need default times.
                if mode == "Use times from spreadsheet":
                    missing_time_dates = [
                        meeting_day
                        for meeting_day in new_meeting_dates
                        if meeting_day not in spreadsheet_times
                    ]
                else:
                    missing_time_dates = new_meeting_dates

                # Default times only appear when needed.
                if missing_time_dates:
                    streamlit.write(
                        f"Provide default times for "
                        f"{len(missing_time_dates)} meeting(s)."
                    )
                    streamlit.write("**Starts**")

                    start_time = _time_selectors(
                        "import_start_input",
                        streamlit.session_state.import_start_time,
                    )

                    streamlit.write("**Ends**")

                    end_time = _time_selectors(
                        "import_end_input",
                        streamlit.session_state.import_end_time,
                    )

                    streamlit.session_state.import_start_time = start_time
                    streamlit.session_state.import_end_time = end_time

                    if end_time <= start_time:
                        streamlit.error(
                            "End time must be after start time."
                        )
                        bitwiseFlag &= ~(1 << 11)

                    else:
                        deadline = (
                            datetime.combine(
                                datetime.today(), end_time
                            )
                            + timedelta(minutes=15)
                        ).strftime("%I:%M %p")

                        streamlit.caption(
                            f"Check-in closes at {deadline}."
                        )
                if len(new_meeting_dates) > 1:
                    streamlit.divider()

                    streamlit.markdown(
                        "<h4 style='text-align:center;'>"
                        "Customize Individual Meeting Times</h4>",
                        unsafe_allow_html=True,
                    )

                    streamlit.caption(
                        "Customize start and end times for new or incomplete meetings."
                    )

                    overrides = (
                        streamlit.session_state.import_time_overrides
                    )

                    selected_date = streamlit.selectbox(
                        "Select meeting to edit",
                        new_meeting_dates,
                        key="import_override_date",
                    )

                    if selected_date in overrides:
                        selected_times = overrides[selected_date]

                    elif (
                        mode == "Use times from spreadsheet"
                        and selected_date in spreadsheet_times
                    ):
                        selected_times = spreadsheet_times[selected_date]

                    else:
                        selected_times = (
                            streamlit.session_state.import_start_time.isoformat(),
                            streamlit.session_state.import_end_time.isoformat(),
                        )

                    streamlit.write("**Meeting start time**")

                    custom_start = _time_selectors(
                        f"custom_start_{selected_date}",
                        time.fromisoformat(selected_times[0]),
                    )

                    streamlit.write("**Meeting end time**")

                    custom_end = _time_selectors(
                        f"custom_end_{selected_date}",
                        time.fromisoformat(selected_times[1]),
                    )

                    if streamlit.button("Save meeting changes"):
                        if custom_end <= custom_start:
                            streamlit.error(
                                "End time must be after start time."
                            )

                        else:
                            overrides[selected_date] = (
                                custom_start.isoformat(),
                                custom_end.isoformat(),
                            )

                            streamlit.success(
                                f"Meeting times saved for {selected_date}."
                            )

                    active_overrides = {
                        meeting_day: times
                        for meeting_day, times in overrides.items()
                        if meeting_day in new_meeting_dates
                    }

                    if active_overrides:
                        streamlit.write("Customized meetings:")

                        for meeting_day, times in sorted(
                            active_overrides.items()
                        ):
                            left, right = streamlit.columns([4, 1])

                            with left:
                                streamlit.write(
                                    f"{meeting_day}: "
                                    f"{_format_time(times[0])} – {_format_time(times[1])}"
                                )

                            with right:
                                if streamlit.button(
                                    "Remove",
                                    key=f"remove_{meeting_day}",
                                ):
                                    del overrides[meeting_day]
                                    streamlit.rerun()

    # Save scheduling information for Stage 3.
    streamlit.session_state.import_spreadsheet_times = (
        spreadsheet_times
    )

    streamlit.session_state.import_valid_spreadsheet_times = (
        valid_spreadsheet_times
    )

    streamlit.session_state.import_existing_meetings = (
        existing_meetings
    )


    # parse name formatting
    for namePos, char in enumerate(nameFormat):
        char = char.lower()
        if char == '{':
            if bitwiseFlag & (1<<13):
                streamlit.error(f"Error: Invalid character \'{{\' in name format at position {namePos}")
                bitwiseFlag &= ~(1<<11)
            else:
                bitwiseFlag |= (1<<13)|(1<<15)
        elif char == '}':
            if bitwiseFlag & (1<<13):
                bitwiseFlag &= ~(1<<13)
            else:
                streamlit.error(f"Error: Invalid character \'}}\' in name format at position {namePos}")
                bitwiseFlag &= ~(1<<11)
        elif char == 'f' or char == 'm' or char == 'l':
            if bitwiseFlag & (1<<13):
                if char == 'f':
                    nameFormatOrder.append(0)
                elif char == 'm':
                    nameFormatOrder.append(1)
                elif char == 'l':
                    nameFormatOrder.append(2)
            else:
                streamlit.error(f"Error: Name format missing \'{{\' before {char} at postion {namePos}")
                bitwiseFlag &= ~(1<<11)
        else:
            if bitwiseFlag & (1<<13):
                streamlit.error(f"Error: Missing character \'}}\' in name format at position {namePos}")
                bitwiseFlag &= ~(1<<11)
            else:
                bitwiseFlag |= (1<<14)
                formatSkipper = f"{formatSkipper}{char}"
        if bitwiseFlag & (1<<15) and formatSkipper != "":
            nameFormatOrder.append(formatSkipper)
            formatSkipper = ""
            bitwiseFlag &= ~((1<<14)|(1<<15))
    save()

    with streamlit.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="bottom"):
        if streamlit.button("Back"):
            back()
        if streamlit.button("Process Data", type="primary") and bitwiseFlag & (1<<11):
            bitwiseFlag ^= (1 << 10) | (1 << 16) # Ends stage 2 | Start stage 3
            update()

elif bitwiseFlag & (1 << 20):
    streamlit.success("Import complete")

    if streamlit.button("Import More", type="primary"):
        for key in list(streamlit.session_state.keys()):
            if key.startswith(("import_", "custom_start_", "custom_end_")):
                del streamlit.session_state[key]

        streamlit.rerun()

elif bitwiseFlag & (1 << 16): # Stage 3 - Put the stuff in the database
    conn = get_connection()
    try:
            formatSkipper = ""
            for processed_rows, (rowPos, entry) in enumerate(
                spreadsheet.iterrows(), start=1
            ):
                # Import name. If name already exists just get its id
                name: str = str(entry[nameRange["columns"][0]])
                first_name: str|None = None
                middle_name: str|None = None
                last_name: str|None = None
                student_id = -1
                for thing in nameFormatOrder:
                    tmp = name.split()[0]
                    if thing == 0 or thing == 1 or thing == 2:
                        if thing == 0:
                            if first_name is None:
                                first_name = tmp
                            else:
                                first_name = f"{first_name} {tmp}"
                        elif thing == 1:
                            if middle_name is None:
                                middle_name = tmp
                            else:
                                middle_name = f"{middle_name} {tmp}"
                        elif thing == 2:
                            if last_name is None:
                                last_name = tmp
                            else:
                                last_name = f"{last_name} {tmp}"
                        name = name.replace(tmp, "", 1)
                    else:
                        name = name.replace(thing, "", 1)
                if first_name is None or last_name is None:
                    formatSkipper = f"Error: For a student to exist in the database they must have both a first and last name. One is missing or malformed. Please try again.  \nFirst: {first_name}  \nLast:{last_name}"
                    raise Exception("First and Last name are required")
                print(1)
                if middle_name is None:
                    student_id = conn.execute(
                        """
                        SELECT ID FROM student
                        WHERE first_name = ? AND last_name = ?
                        """,
                        (first_name, last_name)
                    )
                else:
                    student_id = conn.execute(
                        """
                        SELECT ID FROM student
                        WHERE first_name = ? AND middle_name = ? AND last_name = ?
                        """,
                        (first_name, middle_name, last_name)
                    )

                student_id = student_id.fetchone()
                print(2)
                if student_id is None:
                    student_id = conn.execute(
                             """
                             INSERT INTO student (first_name, middle_name, last_name, active)
                             VALUES (?, ?, ?, ?)
                             """,
                             (first_name, middle_name, last_name, 0)
                    )
                    student_id = student_id.lastrowid
                else:
                    student_id = student_id["id"]
                # Enrolls the student if not already enrolled
                enrollment_status = conn.execute(
                    """
                    SELECT * FROM enrolled
                    WHERE teaching_id = ? AND student_id = ?
                    """,
                    (classId, student_id)
                )
                enrollment_status = enrollment_status.fetchone()
                if enrollment_status is None:
                    enrollment_status = conn.execute(
                            """
                            INSERT INTO enrolled (teaching_id, student_id)
                            VALUES (?, ?)
                            """,
                            (classId, student_id)
                    )
                    enrollment_status = enrollment_status.lastrowid
                print(3)
                # Automatically read the meeting date.
                date_column = dateRange["columns"].dropna().iloc[0]

                meeting_date = parse_import_date(
                    entry[date_column],
                    streamlit.session_state.import_date_format,
                )
                # Find existing meetings before assigning new times.
                existing_meetings = conn.execute(
                    """
                    SELECT id, start_time, end_time
                    FROM scheduled
                    WHERE teaching_id = ?
                      AND date = ?
                      AND is_cancelled = 0
                    """,
                    (classId, meeting_date),
                ).fetchall()

                if len(existing_meetings) > 1:
                    raise ValueError(
                        f"Multiple meetings exist on {meeting_date}. "
                        "Please resolve this before importing."
                    )

                if existing_meetings:
                    # Reuse the existing database schedule.
                    existing = existing_meetings[0]

                    scheduledClass = existing["id"]
                    start_value = existing["start_time"]
                    end_value = existing["end_time"]

                    if not start_value or not end_value:

                        mode = streamlit.session_state.import_time_mode
                        overrides = (
                            streamlit.session_state.import_time_overrides
                        )
                        spreadsheet_times = (
                            streamlit.session_state.import_spreadsheet_times
                        )

                        if meeting_date in overrides:
                            start_value, end_value = overrides[meeting_date]

                        elif (
                            mode == "Use times from spreadsheet"
                            and meeting_date in spreadsheet_times
                        ):
                            start_value, end_value = (
                                spreadsheet_times[meeting_date]
                            )

                        else:
                            start_value = (
                                streamlit.session_state.import_start_time.isoformat()
                            )
                            end_value = (
                                streamlit.session_state.import_end_time.isoformat()
                            )

                        if (
                            time.fromisoformat(end_value)
                            <= time.fromisoformat(start_value)
                        ):
                            raise ValueError(
                                "End time must be after start time."
                            )

                        conn.execute(
                            """
                            UPDATE scheduled
                            SET start_time = ?, end_time = ?
                            WHERE id = ?
                            """,
                            (
                                start_value,
                                end_value,
                                scheduledClass,
                            ),
                        )

                else:
                    # Assign times only to newly created meetings.
                    mode = streamlit.session_state.import_time_mode
                    overrides = (
                        streamlit.session_state.import_time_overrides
                    )
                    spreadsheet_times = (
                        streamlit.session_state.import_spreadsheet_times
                    )

                    # Individual overrides have highest priority.
                    if meeting_date in overrides:
                        start_value, end_value = overrides[meeting_date]

                    # Otherwise, use available spreadsheet times.
                    elif (
                        mode == "Use times from spreadsheet"
                        and meeting_date in spreadsheet_times
                    ):
                        start_value, end_value = (
                            spreadsheet_times[meeting_date]
                        )

                    # Use default times for remaining meetings.
                    else:
                        start_value = (
                            streamlit.session_state.import_start_time.isoformat()
                        )
                        end_value = (
                            streamlit.session_state.import_end_time.isoformat()
                        )

                    # Validate new meeting times.
                    if (
                        time.fromisoformat(end_value)
                        <= time.fromisoformat(start_value)
                    ):
                        raise ValueError(
                            f"End time must be after start time "
                            f"on {meeting_date}."
                        )

                    # Create the new scheduled meeting.
                    cursor = conn.execute(
                        """
                        INSERT INTO scheduled
                            (teaching_id, date, start_time, end_time)
                        VALUES (?, ?, ?, ?)
                        """,
                        (
                            classId,
                            meeting_date,
                            start_value,
                            end_value,
                        ),
                    )

                    scheduledClass = cursor.lastrowid
                # Get the selected Present and Absent cells.
                present_cell = presentString["cells"].dropna().iloc[0]
                absent_cell = absentString["cells"].dropna().iloc[0]
                present_row, present_col = present_cell
                absent_row, absent_col = absent_cell

                present_row = int(present_row)
                absent_row = int(absent_row)

                present_col = spreadsheet.columns.get_loc(present_col)
                absent_col = spreadsheet.columns.get_loc(absent_col)


                present_marker = spreadsheet.iloc[present_row, present_col]
                absent_marker = spreadsheet.iloc[absent_row, absent_col]

                # Read the student's attendance from the same column.
                attendance_value = entry.iloc[present_col]

                if pandas.isna(attendance_value) or not str(attendance_value).strip():
                    status = "Not recorded"
                elif str(attendance_value).strip() == str(present_marker).strip():
                    status = "Present"
                elif str(attendance_value).strip() == str(absent_marker).strip():
                    status = "Absent"
                elif str(attendance_value).strip().lower() == "not recorded":
                    status = "Not recorded"
                else:
                    raise ValueError(
                        f"Unknown attendance value: {attendance_value}"
                    )

                # Save the actual attendance status.
                conn.execute(
                    """
                    INSERT INTO attendance
                        (scheduled_id, student_id, check_in_time,
                        is_deleted, attendance_status)
                    VALUES (?, ?, ?, 0, ?)
                    ON CONFLICT (scheduled_id, student_id)
                    DO UPDATE SET
                        check_in_time = excluded.check_in_time,
                        is_deleted = 0,
                        attendance_status = excluded.attendance_status
                    """,
                    (scheduledClass, student_id, f"{meeting_date} {start_value}", status,),
                )

            conn.commit()

            try:
                attendance_api.finalize_completed_meetings()
            except Exception as error:
                streamlit.warning(f"Import saved, but automatic attendance " f"finalization failed: {error}")
            bitwiseFlag |= (1<<20)
    except Exception as error:
        conn.rollback()
        if formatSkipper == "":
            streamlit.error("Unknown error. Please contact developers. Issues can be sent to https://github.com/Bravo-Eagles/swe-team-beta/issues  \n Just describe the problem and provide the error data from below.")
            streamlit.error(f"{type(error)}  \n{error}  \n{bitwiseFlag}")
        else:
            streamlit.error(formatSkipper)
        if streamlit.button("Back"):
            back()
    else:
        save()
        streamlit.rerun()
    finally:
        conn.close()
    save()

# Rather than "import more" using back() it should probably handle things itself or be reliant on an error state. I want there to be a back button if an error occurs during the writing to the database

print(f"Import: {bin(bitwiseFlag)}")