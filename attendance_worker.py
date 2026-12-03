import time
from datetime import datetime

from api.attendance_api import finalize_completed_meetings


def main():
    print("Automatic attendance worker started.")

    while True:
        try:
            count = finalize_completed_meetings()

            if count > 0:
                print(
                    f"{datetime.now()}: "
                    f"Saved {count} automatic absences."
                )

        except Exception as error:
            print(f"Attendance worker error: {error}")

        # Check for completed meetings every 60 seconds.
        time.sleep(60)


if __name__ == "__main__":
    main()
