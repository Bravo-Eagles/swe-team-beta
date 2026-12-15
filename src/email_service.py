import os
import smtplib
import ssl
from urllib.parse import urlencode
from api.activation_api import create_activation_token
from email.message import EmailMessage
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")


def send_verification_email(email, code, purpose="verification"):
    host = os.getenv("CHECKIN_SMTP_HOST", "smtp.gmail.com")
    port = int(os.getenv("CHECKIN_SMTP_PORT", "465"))
    username = os.getenv("CHECKIN_SMTP_USERNAME")
    password = os.getenv("CHECKIN_SMTP_PASSWORD")

    if not username or not password:
        raise RuntimeError("Email service is not configured.")

    message = EmailMessage()
    message["From"] = username
    message["To"] = email

    if purpose == "password_reset":
            message["Subject"] = "CheckIn Password Reset"
            message.set_content(
                f"Your CheckIn password reset code is: {code}\n\n"
                "This code expires in 10 minutes.\n\n"
                "If you did not request a password reset, ignore this email."
            )
    else:
            message["Subject"] = "CheckIn Email Verification"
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

def send_student_invitation(email, first_name):
    host = os.getenv("CHECKIN_SMTP_HOST", "smtp.gmail.com")
    port = int(os.getenv("CHECKIN_SMTP_PORT", "465"))
    username = os.getenv("CHECKIN_SMTP_USERNAME")
    password = os.getenv("CHECKIN_SMTP_PASSWORD")

    if not username or not password:
        raise RuntimeError("Email service is not configured.")

    message = EmailMessage()
    message["From"] = username
    message["To"] = email
    message["Subject"] = "You've been invited to CheckIn"

    token = create_activation_token(email)

    if token:
        base_url = os.getenv(
            "CHECKIN_BASE_URL",
            "http://localhost:8501"
        ).rstrip("/")

        activation_link = (
            f"{base_url}/activate_account?"
            + urlencode({"token": token})
        )

        message.set_content(
            f"Hello {first_name},\n\n"
            "Your professor has added you to a class on CheckIn.\n\n"
            "Click the link below to activate your account "
            "and create your password:\n\n"
            f"{activation_link}\n\n"
            "This link expires in 24 hours and can only be used once.\n\n"
            "Thank you,\n"
            "The CheckIn Team"
        )
    else:
        message.set_content(
            f"Hello {first_name},\n\n"
            "Your professor has added you to a class on CheckIn.\n\n"
            "You already have an account. "
            "Please log in using your existing password.\n\n"
            "Thank you,\n"
            "The CheckIn Team"
        )

    with smtplib.SMTP_SSL(
        host, port, timeout=15,
        context=ssl.create_default_context()
    ) as server:
        server.login(username, password)
        server.send_message(message)