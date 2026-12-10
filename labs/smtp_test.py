"""Send a test email: uv run python labs/smtp_test.py recipient@example.com."""

import argparse
import os
import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path

from dotenv import load_dotenv


def main() -> None:
    parser = argparse.ArgumentParser(description="Authenticate with SMTP and send a test email.")
    parser.add_argument("recipient", help="Designated test email address")
    args = parser.parse_args()

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    host = os.environ["SMTP_HOST"]
    port = int(os.environ["SMTP_PORT"])
    username = os.environ["SMTP_USERNAME"]
    password = os.environ["SMTP_PASSWORD"]
    use_ssl = os.environ.get("SMTP_USE_SSL", "true").lower() in {"true", "1", "yes"}

    message = EmailMessage()
    message["From"] = "no-reply@strawcas.online"
    message["To"] = args.recipient
    message["Subject"] = "Strawcas HR SMTP test"
    message.set_content("This is a test email from Strawcas HR.")

    context = ssl.create_default_context()
    if use_ssl:
        server = smtplib.SMTP_SSL(host, port, timeout=30, context=context)
    else:
        server = smtplib.SMTP(host, port, timeout=30)

    with server:
        if not use_ssl:
            server.starttls(context=context)
        server.login(username, password)
        print("SMTP authentication succeeded.")
        server.send_message(message)
        print("Test email accepted by the SMTP server. Check the recipient inbox.")


if __name__ == "__main__":
    main()
