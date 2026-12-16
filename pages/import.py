import re
import streamlit, pandas
from datetime import time, datetime, timedelta, date
from api import attendance_api
from src.passwords import require_role
from src.sidebar import sidebar
from src.database import get_connection
from src.style import setup_page

# Must run before any other Streamlit call (including require_login and sidebar)
setup_page("Import Attendance", layout="wide", gradient=False)

#require Login
user = require_role(["TEACHER"])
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
# Error catching for stage 3 needs improved
# Stage 3 has no way to deal with multiple matches, so it just picks one. FIX THIS
# Stage 3 add failsafe for database connection

# Local Variables (Accessable across entire file)
# Streamlit forgets on each pass of the script unless you use st.session_state
if "import_bitwiseFlag" not in streamlit.session_state:
    streamlit.session_state.import_origSpreadsheet = pandas.DataFrame()
    streamlit.session_state.import_modSpreadsheet = pandas.DataFrame()
    streamlit.session_state.import_presentString = pandas.DataFrame() # Character(s) that marks student as present
    streamlit.session_state.import_absentString = pandas.DataFrame() # Character(s) that marks student as absent
    streamlit.session_state.import_dateRange = pandas.DataFrame() # Stores the cell range that contains dates
    streamlit.session_state.import_nameRange = pandas.DataFrame() # Stores the cell range that contains names
    streamlit.session_state.import_startTimeRange = pandas.DataFrame()
    streamlit.session_state.import_endTimeRange = pandas.DataFrame()
    streamlit.session_state.import_selectionData = pandas.DataFrame() # A tmp holder for dataframe selection
    streamlit.session_state.import_nameFormatOrder = [] # Holds format of names
    streamlit.session_state.import_dateFormatOrder = [] # Holds format of names
    streamlit.session_state.import_formatSkipper = ""
    streamlit.session_state.import_classId = 0
    streamlit.session_state.import_bitwiseFlag = 0
    streamlit.session_state.import_start_time = time(1, 0)
    streamlit.session_state.import_end_time = time(1, 0)
    streamlit.session_state.import_default_meetings = {}
    streamlit.session_state.import_time_mode = "Use times from spreadsheet"
    streamlit.session_state.import_time_overrides = {}
    streamlit.session_state.import_date_format = "MM-DD-YYYY"
# This is no longer ordered nicely
# 0 = Database has classes/courses
# 1 = Whether a file has been uploaded
# 2 = Import is XLSX
# 3 = Import is CSV
# 4 = Import is ODS
# 5 = Stage 1
# 6 = Date(s) Location exists
# 7 = Name(s) Location exists
# 8 = Present String exists
# 9 = Absent String exists
# 10 = Valid combination of 5-8
# 11 = Start time exists
# 12 = End time exists
# 13 = Rotate 90 
# 14 = Rotate 180
# 15 = Remove first row
# 16 = Stage 2
# 17 = Valid formatting
# 18 = Seen '{'
# 19 = Format skipper active
# 20 = Format skipper end
# 21 = Stage 3
# 22 = Import to database successful
#  = User confirmed data


# Local Variable Alias
origSpreadsheet = streamlit.session_state.import_origSpreadsheet
modSpreadsheet = streamlit.session_state.import_modSpreadsheet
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
startTimeRange: pandas.DataFrame = streamlit.session_state.import_startTimeRange
endTimeRange: pandas.DataFrame = streamlit.session_state.import_endTimeRange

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


    pattern = str(date_format).strip().upper()

    if not pattern:
        raise ValueError("Enter a date format, such as MM-DD-YYYY.")

    parts = []
    current_part = ""

    for char in pattern:
        if current_part and char != current_part[-1]:
            parts.append(current_part)
            current_part = ""

        current_part += char

    if current_part:
        parts.append(current_part)

    date_parts = [
        part for part in parts
        if part in ("YYYY", "YY", "MM", "DD")
    ]

    if sorted(date_parts) not in (
        ["DD", "MM", "YYYY"],
        ["DD", "MM", "YY"],
    ):
        raise ValueError(
            "Invalid date format. Use MM-DD-YYYY or MM-DD-YY."
        )

    if any(
        part not in ("YYYY","YY", "MM", "DD")
        and any(character.isalnum() for character in part)
        for part in parts
    ):
        raise ValueError("Invalid date format.")

    directives = {
        "YYYY": "%Y",
        "YY" : "%y",
        "MM": "%m",
        "DD": "%d",
    }

    python_format = "".join(
        directives.get(part, part) for part in parts
    )

    text = str(value).strip()

    try:
        parsed = datetime.strptime(text, python_format).date()
        if "YY" in date_parts:
            parsed = parsed.replace(year=2000 + parsed.year % 100)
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



# Saves local variables back into streamlit session_state
def save():
    streamlit.session_state.import_origSpreadsheet = origSpreadsheet
    streamlit.session_state.import_modSpreadsheet = modSpreadsheet
    streamlit.session_state.import_presentString = presentString
    streamlit.session_state.import_absentString = absentString
    streamlit.session_state.import_dateRange = dateRange
    streamlit.session_state.import_nameRange = nameRange
    streamlit.session_state.import_startTimeRange = startTimeRange
    streamlit.session_state.import_endTimeRange = endTimeRange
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
    global bitwiseFlag, startTimeRange, endTimeRange
    if bitwiseFlag & (1 << 5): # Stage 1 -> Stage 0
        bitwiseFlag = 0
        del (streamlit.session_state.import_dataframe, streamlit.session_state.import_origSpreadsheet,
             streamlit.session_state.import_dateRange, streamlit.session_state.import_nameRange,
             streamlit.session_state.import_presentString, streamlit.session_state.import_absentString,
             streamlit.session_state.import_modSpreadsheet)
    elif bitwiseFlag & (1 << 16): # Stage 2 -> Stage 1
        del (streamlit.session_state.import_nameFormatOrder, streamlit.session_state.import_dateFormatOrder)
        bitwiseFlag &= ~((1<<6)|(1<<7)|(1<<8)|(1<<9)|(1<<10)|(1<<11)|(1<<12)|(1<<13)|(1<<14)|(1<<15)|(1<<16)) # Pos 5-16 are set to 0,
        bitwiseFlag |= (1 << 5)
    elif bitwiseFlag & (1<<21): # Stage 3 -> Stage 2
        if bitwiseFlag & (1<<22):
            bitwiseFlag = 0
            nameFormatOrder = [] # Clears list
            dateFormatOrder = [] # Clears list
            update()
        bitwiseFlag &= ~((1<<21)|(1<<22))
        bitwiseFlag |= (1 << 16)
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
        bitwiseFlag |= (1<<0)
        # Grabbing teaching_id from classlist
        classlist_by_id = {c["teaching_id"]: f'{c["class_name"]} ({c["semester"]} {c["year"]})' for c in classlist}
        streamlit.session_state.import_classId = streamlit.selectbox("Class", options=list(classlist_by_id), format_func=lambda format:classlist_by_id[format])
    else:
        streamlit.warning("No classes available. Please create a class first before importing attendance records")

    if streamlit.button("Upload", type="primary"):
        if file is None:
            streamlit.error("Error: No upload")
            bitwiseFlag &= ~(2 | 4 | 8 | 16) # Sets 1,2,3,4 to 0
        elif not bitwiseFlag & (1<<0):
            streamlit.error("Error: No classes available")
            bitwiseFlag &= ~(2 | 4 | 8 | 16) # Sets 1,2,3,4 to 0
        else:
            streamlit.success("Upload: Success")
            user_file_ext = file.name.split('.')[-1].lower()
            print(f"streamlit file: {file.name}\nstreamlit file ext: {user_file_ext}")
            if 'xlsx' in user_file_ext:
                origSpreadsheet = pandas.read_excel(file, header=None) # Requires openpyxl installed
                bitwiseFlag |= (1 << 1) | (1 << 2) # Received XLSX
            elif 'csv' in user_file_ext:
                origSpreadsheet = pandas.read_csv(file, header=None)
                bitwiseFlag |= (1 << 1) | (1 << 3) # Received CSV
            elif 'ods' in user_file_ext:
                origSpreadsheet = pandas.read_excel(file, engine="odf", header=None) # Requies odfpy installed
                bitwiseFlag |= (1 << 1) | (1 << 4) # Received ODS
            else:
                print(f"\nAcceptable document types: csv, ods, xlsx\nUnknown document type: {user_file_ext}\nBitwise: {bin(bitwiseFlag)}")
                streamlit.error(f"\nAcceptable document types: csv, ods, xlsx\nUnknown document type: {user_file_ext}")
                bitwiseFlag &= ~(4 | 8 | 16) # Resets file type flags to 0
            bitwiseFlag |= (1 << 5) # Starts stage 1 - Get user input for data processing
            update()


elif bitwiseFlag & (1 << 5): # Stage 1 - Select data from spreadsheet and put it in usable format
    modSpreadsheet = origSpreadsheet
    inputDefaultText = "Select values from the spreadsheet above"
    streamlit.write("Now we need your help! Select cells in the spreadsheet. When the selection matches an option below, hit Set to lock it in.")
    dataframePlaceholder = streamlit.container()

    # Modifiers for the spreadsheet
    with streamlit.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="bottom", key="spreadsheetModifiers"): 
        checkboxSpacerRow = streamlit.checkbox(label="Remove first row",key="checkboxSpacerRow")
        rotateLeftButton = streamlit.button(label="↺", key="rotateLeftButton")
        rotateRightButton = streamlit.button(label="↻", key="rotateRightButton")
        if checkboxSpacerRow:
            bitwiseFlag |= (1<<15)
        else:
            bitwiseFlag &= ~(1<<15)
        if rotateLeftButton:
            if (bitwiseFlag & (1<<13)) and (bitwiseFlag & (1<<14)): # 270 -> 180
                bitwiseFlag &= ~(1<<13)
            elif (bitwiseFlag & (1<<13)): # 90 -> 0 or 360
                bitwiseFlag &= ~(1<<13)
            elif (bitwiseFlag & (1<<14)): # 180 -> 90
                bitwiseFlag |= (1<<13)
                bitwiseFlag &= ~(1<<14)
            elif not bitwiseFlag & (1<<13|1<<14): # 0 or 360 -> 270
                bitwiseFlag |= (1<<13|1<<14)
        if rotateRightButton:
            if (bitwiseFlag & (1<<13)) and (bitwiseFlag & (1<<14)): # 270 -> 0 or 360 
                bitwiseFlag &= ~(1<<13|1<<14)
            elif (bitwiseFlag & (1<<13)): # 90 -> 180
                bitwiseFlag &= ~(1<<13)
                bitwiseFlag |= (1<<14)
            elif (bitwiseFlag & (1<<14)): # 180 -> 270
                bitwiseFlag |= (1<<13)
            elif not bitwiseFlag & (1<<13|1<<14): # 0 or 360 -> 90
                bitwiseFlag |= (1<<13)

    # Handler for the spreadsheet modifiers
        if (bitwiseFlag & (1<<13)) and (bitwiseFlag & (1<<14)): # 270
            modSpreadsheet = modSpreadsheet.transpose().iloc[::-1, :] 
        elif (bitwiseFlag & (1<<13)): # 90
            modSpreadsheet = modSpreadsheet.transpose().iloc[:, ::-1]
        elif (bitwiseFlag & (1<<14)): # 180
            modSpreadsheet = modSpreadsheet.transpose().iloc[::-1, ::-1]
        if (bitwiseFlag & (1<<15)): # Drop first row
            modSpreadsheet = modSpreadsheet.iloc[1:]
    
    modSpreadsheet.columns = modSpreadsheet.columns.astype(str)

    with dataframePlaceholder:
        streamlit.dataframe(modSpreadsheet, key="import_dataframe", on_select=captureDataSelection, selection_mode=["multi-cell", "multi-column", "multi-row"])
    
    # Here starts the cell selection
    with streamlit.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="bottom", key="card_dates"):
        # If dateRange has been set, display it
        streamlit.session_state["dateRangeBox"] = dateRange.to_string() if bitwiseFlag & (1 << 6) else inputDefaultText
        dateRangeBox = streamlit.text_input(label="Provide the range of cells that contain the date", key="dateRangeBox", disabled=True)
        if streamlit.button("Set", key="setDatesButton", type="primary"): # Set dateRange
            dateRange = pandas.DataFrame({
                "rows": pandas.Series(selectionData.selection["rows"]),
                "columns": pandas.Series(selectionData.selection["columns"]),
                "cells": pandas.Series(selectionData.selection["cells"]),
            })
            bitwiseFlag |= (1 << 6)
            update()
        if streamlit.button("Clear", key='clearDatesButton'): # Clear dateRange
            dateRange = pandas.DataFrame()
            bitwiseFlag &= ~(1 << 6)
            update()
    with streamlit.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="bottom", key="card_names"):
        # If nameRange has been set, display it
        streamlit.session_state["nameRangeBox"] = nameRange.to_string() if bitwiseFlag & (1 << 7) else inputDefaultText
        nameRangeBox = streamlit.text_input(label="Provide the range of cells that contain student's names", key="nameRangeBox", disabled=True)
        if streamlit.button("Set", key="setNamesButton", type="primary"):
            nameRange = pandas.DataFrame({
                "rows": pandas.Series(selectionData.selection["rows"]),
                "columns": pandas.Series(selectionData.selection["columns"]),
                "cells": pandas.Series(selectionData.selection["cells"]),
            })
            bitwiseFlag |= (1 << 7)
            update()
        if streamlit.button("Clear", key='clearNamesButton'):
            nameRange = pandas.DataFrame()
            bitwiseFlag &= ~(1 << 7)
            update()
    with streamlit.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="bottom", key="card_present"):
        # If presentString has been set, display it
        streamlit.session_state["presentStringBox"] = presentString.to_string() if bitwiseFlag & (1 << 8) else inputDefaultText
        presentStringBox = streamlit.text_input(label="Text that marks students as present (Expects one cell)", key="presentStringBox", disabled=True)
        if streamlit.button("Set", key="setPresentButton", type="primary"):
            presentString = pandas.DataFrame({
                "rows": pandas.Series(selectionData.selection["rows"]),
                "columns": pandas.Series(selectionData.selection["columns"]),
                "cells": pandas.Series(selectionData.selection["cells"]),
            })
            bitwiseFlag |= (1 << 8)
            update()
        if streamlit.button("Clear", key='clearPresentButton'):
            presentString = pandas.DataFrame()
            bitwiseFlag &= ~(1 << 8)
            update()
    with streamlit.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="bottom", key="card_absent"):
        # If absentString has been set, display it
        streamlit.session_state["absentStringBox"] = absentString.to_string() if bitwiseFlag & (1 << 9) else inputDefaultText
        absentStringBox = streamlit.text_input(label="Text that marks students as absent (Expects one cell)", key="absentStringBox", disabled=True)
        if streamlit.button("Set", key="setAbsentButton", type="primary"):
            absentString = pandas.DataFrame({
                "rows": pandas.Series(selectionData.selection["rows"]),
                "columns": pandas.Series(selectionData.selection["columns"]),
                "cells": pandas.Series(selectionData.selection["cells"]),
            })
            bitwiseFlag |= (1 << 9)
            update()
        if streamlit.button("Clear", key='clearAbsentButton'):
            absentString = pandas.DataFrame()
            bitwiseFlag &= ~(1 << 9)
            update()
    with streamlit.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="bottom", key="card_start_time"):
        streamlit.session_state["startTimeRangeBox"] = startTimeRange.to_string() if not startTimeRange.empty else inputDefaultText

        startTimeRangeBox = streamlit.text_input(
            label="Provide the range of cells that contain meeting start times (Optional)",
            key="startTimeRangeBox",
            disabled=True
        )

        if streamlit.button("Set", key="setStartTimeButton", type="primary"):
            startTimeRange = pandas.DataFrame({
                "rows": pandas.Series(selectionData.selection["rows"]),
                "columns": pandas.Series(selectionData.selection["columns"]),
                "cells": pandas.Series(selectionData.selection["cells"]),
            })
            update()

        if streamlit.button("Clear", key="clearStartTimeButton"):
            startTimeRange = pandas.DataFrame()
            update()
    with streamlit.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="bottom", key="card_end_time"):
        streamlit.session_state["endTimeRangeBox"] = endTimeRange.to_string() if not endTimeRange.empty else inputDefaultText

        endTimeRangeBox = streamlit.text_input(
            label="Provide the range of cells that contain meeting end times (Optional)",
            key="endTimeRangeBox",
            disabled=True
        )

        if streamlit.button("Set", key="setEndTimeButton", type="primary"):
            endTimeRange = pandas.DataFrame({
                "rows": pandas.Series(selectionData.selection["rows"]),
                "columns": pandas.Series(selectionData.selection["columns"]),
                "cells": pandas.Series(selectionData.selection["cells"]),
            })
            update()

        if streamlit.button("Clear", key="clearEndTimeButton"):
            endTimeRange = pandas.DataFrame()
            update()
    with streamlit.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="bottom"):
        if streamlit.button("Back"):
            back()

        process_clicked = streamlit.button(
            "Process Data",
            type="primary"
        )

    if process_clicked:
         bitwiseFlag &= ~(1 << 10)

         # Error for bad data combinations
         required_flags = (1 << 6) | (1 << 7) | (1 << 8) | (1 << 9)

         if not (bitwiseFlag & required_flags):
             streamlit.error("Error: No selection")

         elif (bitwiseFlag & required_flags) != required_flags:
             streamlit.error(
                "Please select the dates, student names, "
                "Present marker, and Absent marker."
            )

         else:
                bitwiseFlag |= (1 << 10)

        # Error for invalid data entry
         if (bitwiseFlag & (1<<6) or bitwiseFlag & (1<<7)):
            if (("cells" in dateRange.columns and not dateRange["cells"].dropna().empty and not checkCellsInSame(dateRange["cells"])) or
                ("cells" in nameRange.columns and not nameRange["cells"].dropna().empty and not checkCellsInSame(nameRange["cells"]))
            ):
                streamlit.error("Error: Selected cells are not in the same row or column")
                bitwiseFlag &= ~(1<<10)
            if (("cells" in dateRange.columns and not dateRange["cells"].dropna().empty and (not dateRange["rows"].dropna().empty or not dateRange["columns"].dropna().empty)) or
                ("cells" in nameRange.columns and not nameRange["cells"].dropna().empty and (not nameRange["rows"].dropna().empty or not nameRange["columns"].dropna().empty))
            ):
                streamlit.error("Error: Multiple cells and rows or columns have been selected at the same time")
                bitwiseFlag &= ~(1<<10)
         if (bitwiseFlag & (1<<7)) and (not dateRange["cells"].dropna().empty and len(dateRange) == 1):
                streamlit.error("Error: Date Range is a single cell when it should be a range")
                bitwiseFlag &= ~(1<<10)
         if (bitwiseFlag & (1<<7) and (not nameRange["cells"].dropna().empty and len(nameRange) == 1)):
                streamlit.error("Error: Name Range is a single cell when it should be a range")
                bitwiseFlag &= ~(1<<10)
         if (bitwiseFlag & (1<<8) and ((not presentString["rows"].dropna().empty or not presentString["columns"].dropna().empty) or len(presentString) != 1)):
            streamlit.error("Error: The text that marks the students as present is a range when it should be a cell")
            bitwiseFlag &= ~(1<<10)
         if (bitwiseFlag & (1<<9) and ((not absentString["rows"].dropna().empty or not absentString["columns"].dropna().empty) or len(absentString) != 1)):
            streamlit.error("Error: The text that marks the students as absent is a range when it should be a cell")
            bitwiseFlag &= ~(1<<10)
         if bitwiseFlag & (1 << 10):
            bitwiseFlag ^= (1 << 5) | (1 << 16)
            update()
    save() # This save might be unnecessary, but right now it works

elif bitwiseFlag & (1 << 16): # Stage 2 - Figure out formatting
    nameFormatOrder = [] # Clears list
    dateFormatOrder = [] # Clears list
    bitwiseFlag |= (1<<17) # Sets valid formatting to true, until proven otherwise
    # Add actual support for absentString
    streamlit.dataframe(modSpreadsheet)
    streamlit.write("Alright, now we have the data organized. But we aren't quite sure how to read it. Complete the prompts below to import your data.")

    nameFormat = streamlit.text_input("Name formating")
    streamlit.write("{f} - first name, {m} - middle name, {l} - last name")
    # Select the spreadsheet column containing student emails.
    email_column = streamlit.selectbox(
        "Student email column",
        options=[None] + list(modSpreadsheet.columns),
        format_func=lambda column: (
            "Select email column" if column is None
            else f"Column {column}"
        ),
        key="import_email_column",
    )

    if email_column is None:
        streamlit.info("Select the column containing student email addresses.")
        bitwiseFlag &= ~(1 << 17)
    else:
        invalid_rows = []

        for row_number, value in enumerate(
            modSpreadsheet[email_column], start=1
        ):
            email = str(value).strip().lower()

            if (
                pandas.isna(value)
                or len(email) > 255
                or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
            ):
                invalid_rows.append(row_number)

        if invalid_rows:
            streamlit.error(
                f"Missing or invalid email addresses in data rows: "
                f"{', '.join(map(str, invalid_rows))}"
            )
            bitwiseFlag &= ~(1 << 17)
        else:
            streamlit.success("All student email addresses are valid.")
    dateFormat = streamlit.text_input(
        "Date formatting",
        key="import_date_format",
        placeholder="MM-DD-YYYY",
    )

    streamlit.write("EX:MM-DD-YYYY or MM-DD-YY")


    start_column = (
        startTimeRange["columns"].dropna().iloc[0]
        if not startTimeRange.empty
        and not startTimeRange["columns"].dropna().empty
        else None
    )

    end_column = (
        endTimeRange["columns"].dropna().iloc[0]
        if not endTimeRange.empty
        and not endTimeRange["columns"].dropna().empty
        else None
    )

    has_start_column = start_column is not None
    has_end_column = end_column is not None

    has_time_columns = has_start_column or has_end_column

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
        raw_dates = modSpreadsheet[date_column].dropna()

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
        bitwiseFlag &= ~(1 << 17)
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
            f"Example: {date_example} -> "
            f"{datetime.strptime(date_example_interpreted, '%Y-%m-%d').strftime('%B %d, %Y')}"
        )
        # Read only the time columns selected by the user.
    if has_time_columns and meeting_date_error is None:
        try:
            if has_start_column and has_end_column and start_column == end_column:
                raise ValueError(
                    "Start and end times must use different columns."
                )

            for _, entry in modSpreadsheet.iterrows():
                meeting_day = parse_import_date(
                    entry[date_column], dateFormat
                )

                if meeting_day not in new_meeting_dates:
                    continue

                starts, ends = spreadsheet_times.get(
                    meeting_day, (None, None)
                )

                for index, column in enumerate(
                    (start_column, end_column)
                ):
                    if column is None:
                        continue

                    value = entry[column]

                    if pandas.isna(value) or not str(value).strip():
                        continue

                    parsed = parse_import_time(value).isoformat()

                    previous = starts if index == 0 else ends

                    if previous is not None and previous != parsed:
                        raise ValueError(
                            f"Conflicting times for {meeting_day}."
                        )

                    if index == 0:
                        starts = parsed
                    else:
                        ends = parsed

                if starts and ends:
                    if time.fromisoformat(ends) <= time.fromisoformat(starts):
                        raise ValueError(
                            f"End time must be after start time "
                            f"on {meeting_day}."
                        )

                spreadsheet_times[meeting_day] = (starts, ends)

        except (ValueError, TypeError, KeyError) as error:
            spreadsheet_time_error = str(error)
            spreadsheet_times = {}

    # Save scheduling information for Stage 3.
    streamlit.session_state.import_meeting_dates = meeting_dates
    streamlit.session_state.import_new_meeting_dates = new_meeting_dates
    streamlit.session_state.import_existing_meetings = existing_meetings
    streamlit.session_state.import_incomplete_meetings = incomplete_meetings
    streamlit.session_state.import_spreadsheet_times = spreadsheet_times
    streamlit.session_state.import_spreadsheet_time_error = spreadsheet_time_error
    # parse name formatting
    for namePos, char in enumerate(nameFormat):
        char = char.lower()
        if char == '{':
            if bitwiseFlag & (1<<18):
                streamlit.error(f"Error: Invalid character \'{{\' in name format at position {namePos}")
                bitwiseFlag &= ~(1<<17)
            else:
                bitwiseFlag |= (1<<18)|(1<<20)
        elif char == '}':
            if bitwiseFlag & (1<<18):
                bitwiseFlag &= ~(1<<18)
            else:
                streamlit.error(f"Error: Invalid character \'}}\' in name format at position {namePos}")
                bitwiseFlag &= ~(1<<17)
        elif char == 'f' or char == 'm' or char == 'l':
            if bitwiseFlag & (1<<18):
                if char == 'f':
                    nameFormatOrder.append(0)
                elif char == 'm':
                    nameFormatOrder.append(1)
                elif char == 'l':
                    nameFormatOrder.append(2)
            else:
                streamlit.error(f"Error: Name format missing \'{{\' before {char} at postion {namePos}")
                bitwiseFlag &= ~(1<<17)
        else:
            if bitwiseFlag & (1<<18):
                streamlit.error(f"Error: Missing character \'}}\' in name format at position {namePos}")
                bitwiseFlag &= ~(1<<17)
            else:
                bitwiseFlag |= (1<<19)
                formatSkipper = f"{formatSkipper}{char}"
        if bitwiseFlag & (1<<20) and formatSkipper != "":
            nameFormatOrder.append(formatSkipper)
            formatSkipper = ""
            bitwiseFlag &= ~((1<<19)|(1<<20))
    save()

    with streamlit.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="bottom"):
        if streamlit.button("Back"):
            back()
        if streamlit.button("Process Data", type="primary") and bitwiseFlag & (1<<17):
            bitwiseFlag ^= (1 << 16) | (1 << 21) # Ends stage 2 | Start stage 3
            update()

elif bitwiseFlag & (1 << 22):
    streamlit.success("Import complete")

    if streamlit.button("Import More", type="primary"):
        for key in list(streamlit.session_state.keys()):
            if key.startswith(("import_", "custom_start_", "custom_end_")):
                del streamlit.session_state[key]


elif bitwiseFlag & (1 << 21): # Stage 3 - Put the stuff in the database
      # Retrieve scheduling information from Stage 2.
    meeting_dates = streamlit.session_state.import_meeting_dates
    new_meeting_dates = streamlit.session_state.import_new_meeting_dates
    existing_meetings = streamlit.session_state.import_existing_meetings
    incomplete_meetings = streamlit.session_state.import_incomplete_meetings
    spreadsheet_times = streamlit.session_state.import_spreadsheet_times
    spreadsheet_time_error = streamlit.session_state.import_spreadsheet_time_error

    streamlit.subheader("Review Meeting Schedules")
    streamlit.markdown("""
    <style>
        .st-key-import_schedule_table,
        .st-key-import_default_card,
        .st-key-import_custom_card {
            background-color: #ffffff;
            border: 1px solid #d9dee5;
            border-radius: 14px;
            padding: 18px;
            box-shadow: 0 3px 10px rgba(0, 0, 0, 0.06);
        }

        .st-key-import_default_card h4,
        .st-key-import_custom_card h4 {
            background-color: transparent;
            color: #003b70 !important;
            border-bottom: 2px solid #D4AA00;
            border-radius: 0;
            padding: 8px 0 12px 0;
            font-size: 20px;
            font-weight: 600;
            margin-bottom: 8px;
        }

        .st-key-import_default_card .stButton button,
        .st-key-import_custom_card .stButton button {
            border-radius: 8px;
        }
    </style>
    """, unsafe_allow_html=True)

       # Collect available start and end times.
    available_times = {}

    for meeting_day in new_meeting_dates:
        db_start, db_end = incomplete_meetings.get(
            meeting_day, (None, None)
        )

        sheet_start, sheet_end = spreadsheet_times.get(
            meeting_day, (None, None)
        )

        available_times[meeting_day] = (
            sheet_start or db_start,
            sheet_end or db_end
        )

    # Identify meetings with missing times.
    missing_start = [
        day for day, times in available_times.items()
        if not times[0]
    ]

    missing_end = [
        day for day, times in available_times.items()
        if not times[1]
    ]

    # Display scheduling instructions.
    if missing_start and missing_end:
        streamlit.info(
            "Please provide the missing start and end times."
        )
    elif missing_start:
        streamlit.info("Please provide the missing start times.")
    elif missing_end:
        streamlit.info("Please provide the missing end times.")

        # Display current meeting schedules.
    meeting_schedule = []

    for day in meeting_dates:
        if day in existing_meetings:
            starts, ends = existing_meetings[day]

        elif day in streamlit.session_state.import_time_overrides:
            starts, ends = streamlit.session_state.import_time_overrides[day]

        elif day in streamlit.session_state.import_default_meetings:
            starts, ends = streamlit.session_state.import_default_meetings[day]

        else:
            starts, ends = available_times.get(day, (None, None))


        meeting_schedule.append({
            "Meeting Date": day,
            "Start Time": _format_time(starts),
            "End Time": _format_time(ends),
        })

    with streamlit.container(
        border=True,
        key="import_schedule_table"
    ):
        streamlit.markdown("### Meeting Schedules")

        streamlit.dataframe(
            pandas.DataFrame(meeting_schedule),
            hide_index=True,
            width="stretch"
        )

    # Create the scheduling editor layout.
    if missing_start or missing_end:
        default_col, custom_col = streamlit.columns(
            2, gap="large"
        )
    else:
        custom_col = streamlit.container()

    # Assign default meeting times.
    if missing_start or missing_end:
        with default_col.container(
            border=True,
            key= "import_default_card"
            ):
            streamlit.markdown(
                "<h4 style='text-align: center;'>"
                "Set Default Meeting Times</h4>",
                unsafe_allow_html=True
            )

            streamlit.caption(
                "Assign times to meetings that need scheduling."
            )

            known_starts = sorted({
                starts
                for day, (starts, ends) in available_times.items()
                if starts and (not starts or not ends)
                and day not in streamlit.session_state.import_time_overrides
            })

            known_ends = sorted({
                ends
                for day, (starts, ends) in available_times.items()
                if ends and (not starts or not ends)
                and day not in streamlit.session_state.import_time_overrides
            })

            streamlit.markdown("**Start Time**")

            default_start = _time_selectors(
                "import_default_start",
                time.fromisoformat(known_starts[0])
                if known_starts else time(1, 0)
            )

            streamlit.markdown("**End Time**")

            default_end = _time_selectors(
                "import_default_end",
                time.fromisoformat(known_ends[0])
                if known_ends else time(1, 0)
            )
            if streamlit.button(
                "Save",
                key="import_save_default",
                width="stretch",
                type="primary"
            ):
                if default_end <= default_start:
                    streamlit.error("End time must be after start time.")
                else:
                    for day, (starts, ends) in available_times.items():
                        if day in streamlit.session_state.import_time_overrides:
                            continue

                        if starts and ends:
                            continue

                        streamlit.session_state.import_default_meetings[day] = (
                            default_start.isoformat(),
                            default_end.isoformat()
                        )

                    streamlit.session_state.import_default_saved = True
                    streamlit.rerun()

            if streamlit.session_state.pop("import_default_saved", False):
                streamlit.success("Default meeting times saved!", icon="✅")

    # Allow individual meeting time customization.
    if new_meeting_dates:
        with custom_col.container(
            border=True,
            key="import_custom_card"
            ):
            streamlit.markdown(
                "<h4 style='text-align: center;'>"
                "Customize Individual Meeting Times</h4>",
                unsafe_allow_html=True
            )

            selected_date = streamlit.selectbox(
                "Select a meeting date",
                new_meeting_dates,
                key="import_custom_date"
            )

            selected_times = (
                streamlit.session_state.import_time_overrides.get(selected_date)
                or streamlit.session_state.import_default_meetings.get(selected_date)
                or available_times[selected_date]
            )

            streamlit.markdown("**Start Time**")

            custom_start = _time_selectors(
                f"import_custom_start_{selected_date}_{selected_times[0]}",
                time.fromisoformat(selected_times[0])
                if selected_times[0] else time(1, 0)
            )

            streamlit.markdown("**End Time**")

            custom_end = _time_selectors(
                f"import_custom_end_{selected_date}_{selected_times[1]}",
                time.fromisoformat(selected_times[1])
                if selected_times[1] else time(1, 0)
            )

            if streamlit.button(
                "Save",
                key="import_save_custom",
                width="stretch",
                type="primary"
            ):
                if custom_end <= custom_start:
                    streamlit.error(
                        "End time must be after start time."
                    )
                else:
                    streamlit.session_state.import_time_overrides[selected_date] = (
                        custom_start.isoformat(),
                        custom_end.isoformat()
                    )

                    streamlit.session_state.import_default_meetings.pop(
                        selected_date, None
                    )

                    streamlit.session_state.import_custom_saved = True
                    streamlit.rerun()

            if streamlit.session_state.pop(
                "import_custom_saved", False
            ):
                streamlit.success(
                    "Customized meeting time saved!",
                    icon="✅"
                )

    streamlit.divider()
                       # Collect confirmed meeting times.
    confirmed_times = {}
    unassigned_dates = []

    for day in new_meeting_dates:
        starts, ends = (
            streamlit.session_state.import_time_overrides.get(day)
            or streamlit.session_state.import_default_meetings.get(day)
            or available_times[day]
        )

        if not starts or not ends:
            unassigned_dates.append(day)
            continue

        if time.fromisoformat(ends) <= time.fromisoformat(starts):
            unassigned_dates.append(day)
            continue

        confirmed_times[day] = (starts, ends)

    if unassigned_dates:
        streamlit.info(
            "All meetings must have valid start and end times "
            "before importing."
        )
    else:
        streamlit.success("All meeting times are confirmed.")

    if streamlit.button("← Back", key="import_stage3_back"):
        back()
    # Require final confirmation before database changes.
    import_clicked = streamlit.button(
        "Import Attendance",
        disabled=bool(unassigned_dates),
        type="primary"
    )

    if not import_clicked:
        streamlit.stop()
    conn = get_connection()
    try:
            formatSkipper = ""
            for processed_rows, (rowPos, entry) in enumerate(
                modSpreadsheet.iterrows(), start=1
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
            # Identify students by email instead of name.
                                email_column = streamlit.session_state.import_email_column
                                email = str(entry[email_column]).strip().lower()

                                if (
                                    len(email) > 255
                                    or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
                                ):
                                    raise ValueError(
                                        f"Invalid student email in row {processed_rows}."
                                    )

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
                                    raise ValueError(
                                        f"Conflicting student records for {email}."
                                    )

                                if matches:
                                    student_id = matches[0]["id"]
                                else:
                                    student_id = conn.execute(
                                        """
                                        INSERT INTO student
                                            (first_name, middle_name, last_name, email, active)
                                        VALUES (?, ?, ?, ?, 0)
                                        """,
                                        (first_name, middle_name, last_name, email),
                                    ).lastrowid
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
                        start_value, end_value = confirmed_times[meeting_date]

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
                  # Use the confirmed meeting times from Stage 3.
                    start_value, end_value = confirmed_times[meeting_date]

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

                present_col = modSpreadsheet.columns.get_loc(present_col)
                absent_col = modSpreadsheet.columns.get_loc(absent_col)


                present_marker = modSpreadsheet.iloc[present_row, present_col]
                absent_marker = modSpreadsheet.iloc[absent_row, absent_col]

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
    except Exception as error:
        conn.rollback()
        bitwiseFlag &= ~(1<<22)
        if formatSkipper == "":
            streamlit.error("Unknown error. Please contact developers. Issues can be sent to https://github.com/Bravo-Eagles/swe-team-beta/issues  \n Just describe the problem and provide the error data from below.")
            streamlit.error(f"{type(error)}  \n{error}  \n{bitwiseFlag}")
        else:
            streamlit.error(formatSkipper)
        if streamlit.button("Back"):
            back()
    else:
        bitwiseFlag |= (1<<22)
        save()
        streamlit.rerun()
    finally:
        conn.close()
    save()

# Rather than "import more" using back() it should probably handle things itself or be reliant on an error state. I want there to be a back button if an error occurs during the writing to the database

print(f"Import: {bin(bitwiseFlag)}")
