"""Emails certificates from a visitor's Gmail, one at a time in the background."""

import re
import threading
from email.message import EmailMessage

from app.db import database
from app.services import google
from app.services.certificates import Batch, Certificate
from app.services.google import Account
from app.services.people import valid_email

MAX_BATCHES = 20  # for all visitors together

# The latest batches, kept in memory so they can be emailed. Restarting the app forgets them.
batches: dict[str, Batch] = {}
lock = threading.Lock()


class MailError(Exception):
    """The emails cannot be sent; the message says why."""


def remember(batch: Batch) -> None:
    """Keep the batch for emailing. It replaces the visitor's last one; the oldest are dropped."""
    with lock:
        batches[batch.id] = batch
        for old in list(batches.values()):
            replaced = old.owner == batch.owner and old is not batch
            if (replaced or len(batches) > MAX_BATCHES) and not old.sending:
                del batches[old.id]


def check_message(subject: str, message: str) -> None:
    if not subject.strip() or not message.strip():
        raise MailError("Write a subject and a message first.")
    unknown = set(re.findall(r"\{[^{}]*\}", subject + message)) - {"{name}"}
    if unknown:
        raise MailError(f"Only {{name}} can be filled in. Remove {', '.join(sorted(unknown))}.")


def waiting(batch: Batch) -> list[Certificate]:
    """Certificates with a usable email that haven't been sent yet."""
    return [c for c in batch.certificates if c.status != "sent" and valid_email(c.email)]


def build_email(
    batch: Batch, certificate: Certificate, sender: str, to: str, subject: str, message: str
) -> EmailMessage:
    email = EmailMessage()
    email["From"] = sender
    email["To"] = to
    email["Subject"] = " ".join(subject.replace("{name}", certificate.name).split())
    email.set_content(message.replace("{name}", certificate.name))
    email.add_attachment(batch.draw(certificate), maintype="image", subtype="png", filename=certificate.filename)
    return email


def send_test(batch: Batch, account: Account, subject: str, message: str) -> None:
    """Send the first certificate to the visitor's own address."""
    check_message(subject, message)
    certificate = next(iter(waiting(batch)), batch.certificates[0])
    google.send(account, build_email(batch, certificate, account.email, account.email, subject, message))


def start_sending(batch: Batch, account: Account, subject: str, message: str) -> None:
    """Email everyone who hasn't been sent theirs. Calling it again retries the failures."""
    check_message(subject, message)
    with lock:  # two clicks at once can't both start
        if batch.sending:
            raise MailError("These emails are already being sent.")
        if not waiting(batch):
            raise MailError("There is nobody left to email.")
        batch.sending = True
        batch.error = ""
    threading.Thread(target=send_all, args=(batch, account, subject, message), daemon=True).start()


def send_all(batch: Batch, account: Account, subject: str, message: str) -> None:
    try:
        for certificate in waiting(batch):
            try:
                email = build_email(batch, certificate, account.email, certificate.email, subject, message)
                google.send(account, email)
            except google.BadAddress:
                set_status(certificate, "failed")  # only this address is bad: carry on
            except Exception:
                set_status(certificate, "failed")
                raise  # the next ones would fail too: stop here
            else:
                set_status(certificate, "sent")
    except google.GoogleError as e:
        batch.error = str(e)
        if isinstance(e, google.SignInAgain):
            google.sign_out(batch.owner)  # so the page asks them to sign in again
    except Exception as e:
        print(f"Email error: {type(e).__name__}: {e}")
        batch.error = "Something went wrong, so sending stopped."
    finally:
        batch.sending = False


def set_status(certificate: Certificate, status: str) -> None:
    certificate.status = status
    try:
        database.save_email(certificate.id, certificate.email, status)
    except database.DatabaseError as e:
        print(f"Couldn't record the email to certificate {certificate.id}: {e}")
