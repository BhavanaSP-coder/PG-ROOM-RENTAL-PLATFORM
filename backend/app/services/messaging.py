"""Optional email and SMS delivery. With no provider configured, in-app notices still work."""
import logging
import smtplib
from email.message import EmailMessage
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from base64 import b64encode

from ..config import settings

log = logging.getLogger("sgl.messaging")


def send_email_message(recipient: str, subject: str, body: str) -> bool:
    if not (settings.smtp_host and settings.smtp_from):
        return False
    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=8) as server:
            if settings.smtp_starttls:
                server.starttls()
            if settings.smtp_username:
                server.login(settings.smtp_username, settings.smtp_password)
            server.send_message(message)
        return True
    except Exception:
        log.exception("Email delivery failed")
        return False


def send_sms_message(recipient: str, body: str) -> bool:
    if not (settings.twilio_account_sid and settings.twilio_auth_token and settings.twilio_from_number and recipient):
        return False
    url = f"https://api.twilio.com/2010-04-01/Accounts/{settings.twilio_account_sid}/Messages.json"
    payload = urlencode({"From": settings.twilio_from_number, "To": recipient, "Body": body}).encode()
    auth = b64encode(f"{settings.twilio_account_sid}:{settings.twilio_auth_token}".encode()).decode()
    request = Request(url, data=payload, headers={"Authorization": f"Basic {auth}", "Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urlopen(request, timeout=8) as response:
            return 200 <= response.status < 300
    except Exception:
        log.exception("SMS delivery failed")
        return False


def deliver_notice(user, title: str, body: str) -> None:
    if user.email_notifications:
        send_email_message(user.email, f"SGL PG · {title}", body)
    if user.sms_notifications and user.phone:
        send_sms_message(user.phone, f"SGL PG: {title}. {body}")
