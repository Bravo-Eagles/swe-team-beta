import os
import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")


def send_verification_email(email, code):
    host = os.getenv("CHECKIN_SMTP_HOST", "smtp.gmail.com")
    port = int(os.getenv("CHECKIN_SMTP_PORT", "587"))
    username = os.getenv("CHECKIN_SMTP_USERNAME")
    password = os.getenv("CHECKIN_SMTP_PASSWORD")

    if not username or not password:
        raise RuntimeError("Email service is not configured.")

    message = EmailMessage()
    message["Subject"] = "CheckIn Email Verification"
    message["From"] = username
    message["To"] = email

    message.set_content(
        f"Your CheckIn verification code is: {code}\n\n"
        "This code expires in 10 minutes.\n\n"
        "If you did not request this code, ignore this email."
    )

    with smtplib.SMTP_SSL(
            host, port, timeout=15,
            context=ssl.create_default_context()
        ) as server:
            server.login(username, password)
            server.send_message(message)