"""Send email through any SMTP service. Slow, so call it only from a background job."""

import smtplib
import ssl
from email.message import EmailMessage

from app.core.config import settings

TIMEOUT_SECONDS = 20


class EmailNotSent(Exception):
    """Says only what kind of failure it was: the original error can hold the address."""


def send_email(to: str, subject: str, text: str) -> None:
    message = EmailMessage()
    message["From"] = settings.email_from
    message["To"] = to
    message["Subject"] = subject
    message.set_content(text)
    failure = ""
    try:
        with _connect() as smtp:
            if settings.smtp_username:
                smtp.login(settings.smtp_username, settings.smtp_password.get_secret_value())
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException) as error:
        failure = type(error).__name__
    if failure:  # raised out here so that the original error isn't attached
        raise EmailNotSent(failure)


def _connect() -> smtplib.SMTP:
    host, port = settings.smtp_host, settings.smtp_port
    if settings.smtp_security == "tls":
        context = ssl.create_default_context()
        return smtplib.SMTP_SSL(host, port, timeout=TIMEOUT_SECONDS, context=context)
    smtp = smtplib.SMTP(host, port, timeout=TIMEOUT_SECONDS)
    if settings.smtp_security == "starttls":
        try:
            smtp.starttls(context=ssl.create_default_context())
        except Exception:
            smtp.close()
            raise
    return smtp
