import ssl
from collections.abc import Callable
from contextlib import closing
from email.message import EmailMessage
from smtplib import SMTP, SMTP_SSL, SMTPException
from typing import Literal

from backend.config import Settings

SENDER = "no-reply@strawcas.online"
SUBJECT = "We received your Strawcas HR demo request"
BODY = """Thank you for requesting a Strawcas HR demo.

We received your request and will contact you at this address about the demo.

Strawcas HR
"""
ConfirmationFailure = Literal[
    "not_configured", "smtp_error", "connection_error", "timeout", "configuration_error"
]
SendConfirmation = Callable[[str], ConfirmationFailure | None]


class HostingerSMTP:
    def __init__(self, settings: Settings):
        self.settings = settings

    def send_confirmation(self, recipient: str) -> ConfirmationFailure | None:
        settings = self.settings
        password = settings.smtp_password.get_secret_value()
        if not settings.smtp_host or not settings.smtp_username or not password:
            return "not_configured"
        message = EmailMessage()
        message["From"] = SENDER
        message["To"] = recipient
        message["Subject"] = SUBJECT
        message.set_content(BODY)
        try:
            with closing(self.connect()) as connection:
                connection.login(settings.smtp_username, password)
                connection.send_message(message, from_addr=SENDER, to_addrs=[recipient])
        except TimeoutError:
            return "timeout"
        except SMTPException:
            return "smtp_error"
        except OSError:
            return "connection_error"
        except (ValueError, OverflowError):
            return "configuration_error"
        return None

    def connect(self) -> SMTP:
        settings = self.settings
        context = ssl.create_default_context()
        host, port, timeout = settings.smtp_host, settings.smtp_port, settings.smtp_timeout_seconds
        if settings.smtp_use_ssl:
            return SMTP_SSL(host, port, timeout=timeout, context=context)
        connection = SMTP(host, port, timeout=timeout)
        try:
            connection.starttls(context=context)
        except OSError:
            connection.close()
            raise
        return connection
