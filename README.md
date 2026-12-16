# CheckIn - Student Attendance Tracker

## Project Overview

The CheckIn is a web application built with Python and Streamlit to help professors manage student attendance and monitor classroom participation.

The application provides tools for tracking attendance, managing class meetings, viewing student attendance history, and collecting student feedback through exit slips.

## Features

- **Student Dashboard:** Students can view their enrolled classes and attendance history.
- **Attendance Management:** Professors can mark students present or absent and update check-in times.
- **Attendance Data Editor:** Select class offerings and meetings, manage attendance records, and add meeting dates.
- **Exit Slips:** Students can submit responses to questions associated with class meetings.
- **AI-Powered Summaries:** Professors can generate AI summaries of student exit slip responses to identify learning themes, areas of confusion, and suggested follow-up.
- **Class Management:** Manage classes, teaching assignments, and student enrollments.

## Technologies Used

- Python
- Streamlit
- SQLite
- UV (Python package and project manager)
- AI API integration

## Installation and Setup

You can add required packages with 
`uv add (Package)`

Email Verification and Password Reset Setup

Email verification and password resets require SMTP configuration.

Local Setup

Enable two-step verification on your Gmail account.

Generate a Google App Password.

Copy .env.example to .env.

Replace the placeholder email address and app password with your own credentials.

Restart the application.

Security Features

Email verification is required before students can join a class.

Verification and password reset codes expire after 10 minutes.

Codes are stored as hashes in the database.

Resending codes requires a 60-second cooldown.

Each code allows a maximum of five incorrect attempts.

Password resets invalidate existing login sessions.

Important Notes

Never commit .env or share SMTP credentials.

Automated tests mock email delivery and do not require SMTP credentials.

A dedicated application email account is recommended for deployment.
### 1. Install UV

UV is a Python package manager that simplifies dependency management and virtual environments.

Installation instructions are available at [UV Installation](https://docs.astral.sh/uv/#installation).

**Mac/Linux:**

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

**Windows (PowerShell):**

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

### 2. Run the Application

Once UV is installed, navigate to the project directory and run:

```bash
uv run streamlit run main.py
```

This starts the Streamlit application.

### 3. Add Dependencies

To add additional Python packages, run:

```bash
uv add package-name
```

Replace `package-name` with the package you want to install.

## AI Summaries Configuration

The AI summary feature allows professors to generate summaries of student exit slip responses.

### Student Usage

1. Students open the **Exit Slip** page.
2. Select an enrolled class meeting.
3. Submit a response to the meeting's question.
4. Responses are saved in SQLite. A repeat submission updates the student's response for that meeting.

### Professor Usage

1. Professors navigate to **Professor Dashboard → View Class → Scheduled Sessions**.
2. Select a class meeting.
3. Click **Generate AI summary** to request a summary.

Opening the page, changing meetings, and submitting exit slips do not automatically trigger AI requests. Updated submissions are flagged until the professor manually requests another summary.

Only the teacher assigned to a meeting can read its responses. Students cannot view other students' submissions.

### API Configuration

Set `AI_API_KEY` in the server environment before starting Streamlit.

Optionally, set `AI_API_URL` to an OpenAI-compatible Responses API base URL.

The default URL is:

```text
https://rocky.cs.kent.edu/v1
```

The existing `AIRequest` integration selects the first model returned by the server.

**Important:** Never commit API keys or other sensitive credentials to the repository. Provider and key settings management is tracked separately in issue #74.

Only questions and response text are sent for summarization. Account IDs, student profile names, and timestamps are not added to the prompt, although response text may itself contain personal information.

AI summaries cover:
- Learning themes
- Areas of confusion
- Suggested follow-up

Requests can time out, and errors can be retried manually. Automated tests do not send real student submissions.

## Project Information

This project was developed as part of a Software Engineering course project.

Repository: [swe-team-beta](https://github.com/Bravo-Eagles/swe-team-beta)
