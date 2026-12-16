"""Emails certificates through Gmail, one at a time in the background."""

import os
import re
import smtplib
import threading
from email.message import EmailMessage

from app import database
from app.certificates import Batch, Certificate
from app.people import valid_email

MAX_BATCHES = 5

# The latest batches, kept in memory so they can be emailed. Restarting the app forgets them.
batches: dict[str, Batch] = {}
lock = threading.Lock()


class MailError(Exception):
    """The emails cannot be sent; the message says why."""


def remember(batch: Batch) -> None:
    """Keep the batch for emailing, dropping the oldest ones that aren't being sent."""
    with lock:
        batches[batch.id] = batch
        for old in list(batches.values())[:-MAX_BATCHES]:
            if not old.sending:
                del batches[old.id]


def is_set_up() -> bool:
    return all(os.getenv(key) for key in ("GMAIL_ADDRESS", "GMAIL_APP_PASSWORD", "SEND_PASSWORD"))


def check_message(subject: str, message: str) -> None:
    if not subject.strip() or not message.strip():
        raise MailError("Write a subject and a message first.")
    unknown = set(re.findall(r"\{[^{}]*\}", subject + message)) - {"{name}"}
    if unknown:
        raise MailError(f"Only {{name}} can be filled in. Remove {', '.join(sorted(unknown))}.")


def waiting(batch: Batch) -> list[Certificate]:
    """Certificates with a usable email that haven't been sent yet."""
    return [c for c in batch.certificates if c.status != "sent" and valid_email(c.email)]


def connect() -> smtplib.SMTP_SSL:
    server = smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30)
    try:
        # Google shows app passwords with spaces in them, but they aren't part of it.
        server.login(os.environ["GMAIL_ADDRESS"], os.environ["GMAIL_APP_PASSWORD"].replace(" ", ""))
    except Exception:
        server.close()
        raise
    return server


def build_email(batch: Batch, certificate: Certificate, to: str, subject: str, message: str) -> EmailMessage:
    email = EmailMessage()
    email["From"] = os.environ["GMAIL_ADDRESS"]
    email["To"] = to
    email["Subject"] = " ".join(subject.replace("{name}", certificate.name).split())
    email.set_content(message.replace("{name}", certificate.name))
    email.add_attachment(batch.draw(certificate), maintype="image", subtype="png", filename=certificate.filename)
    return email


def explain(error: Exception) -> str:
    """Turn a sending error into something the user can act on."""
    print(f"Email error: {type(error).__name__}: {error}")
    if isinstance(error, smtplib.SMTPAuthenticationError):
        return "Gmail rejected the login. Check GMAIL_ADDRESS and GMAIL_APP_PASSWORD in .env."
    if isinstance(error, (smtplib.SMTPDataError, smtplib.SMTPSenderRefused)):
        return "Gmail refused to send. You may have reached its daily limit; try again tomorrow."
    return "Couldn't send through Gmail. Check the internet connection and try again."


def send_test(batch: Batch, subject: str, message: str) -> str:
    """Send the first certificate to the Gmail account itself, and return that address."""
    check_message(subject, message)
    address = os.environ["GMAIL_ADDRESS"]
    certificate = next(iter(waiting(batch)), batch.certificates[0])
    try:
        with connect() as server:
            server.send_message(build_email(batch, certificate, address, subject, message))
    except Exception as e:
        raise MailError(explain(e)) from e
    return address


def start_sending(batch: Batch, subject: str, message: str) -> None:
    """Email everyone who hasn't been sent theirs. Calling it again retries the failures."""
    check_message(subject, message)
    with lock:  # two clicks at once can't both start
        if batch.sending:
            raise MailError("These emails are already being sent.")
        if not waiting(batch):
            raise MailError("There is nobody left to email.")
        batch.sending = True
        batch.error = ""
    threading.Thread(target=send_all, args=(batch, subject, message), daemon=True).start()


def send_all(batch: Batch, subject: str, message: str) -> None:
    try:
        with connect() as server:
            for certificate in waiting(batch):
                try:
                    server.send_message(build_email(batch, certificate, certificate.email, subject, message))
                except smtplib.SMTPRecipientsRefused:
                    set_status(certificate, "failed")  # only this address is bad: carry on
                except Exception:
                    set_status(certificate, "failed")
                    raise  # the next ones would fail too: stop here
                else:
                    set_status(certificate, "sent")
    except Exception as e:
        # Gmail may hang up while saying goodbye, after everything was sent.
        if waiting(batch):
            batch.error = explain(e)
    finally:
        batch.sending = False


def set_status(certificate: Certificate, status: str) -> None:
    certificate.status = status
    try:
        database.save_email(certificate.id, certificate.email, status)
    except database.DatabaseError as e:
        print(f"Couldn't record the email to certificate {certificate.id}: {e}")
