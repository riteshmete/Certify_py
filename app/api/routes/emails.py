"""Writing the email and sending certificates."""

import ipaddress
from urllib.parse import urlsplit

from fastapi import APIRouter, Form, HTTPException, Request

from app.api.deps import can_use_groq, signed_in_account
from app.services import ai, google, mailer
from app.services.certificates import Batch
from app.services.people import valid_email

router = APIRouter()


@router.post("/draft")
def draft(request: Request, event: str = Form(...), tone: str = Form("friendly")):
    """Draft the email with Groq, or give a plain one if that isn't possible."""
    if can_use_groq(request):
        try:
            return ai.draft_email(event, tone) | {"ai": True}
        except Exception as e:
            print(f"Groq email draft failed, using the plain one: {e}")
    return ai.default_email(event) | {"ai": False}


def find_batch(batch_id: str, request: Request) -> Batch:
    """Find the batch, if this visitor made it."""
    batch = mailer.batches.get(batch_id)
    if not batch or batch.owner != request.cookies.get("session"):
        raise HTTPException(404, "These certificates are no longer in memory. Generate them again to email them.")
    return batch


def is_local(url: str) -> bool:
    """Whether the address only works on this computer or network."""
    host = urlsplit(url).hostname or "localhost"
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return host == "localhost"


@router.get("/batches/{batch_id}")
def batch_status(batch_id: str, request: Request):
    """Who is in the batch and whether they have been emailed."""
    batch = find_batch(batch_id, request)
    sending = batch.sending  # read first, so "finished" is never reported with old statuses
    return {
        "sending": sending,
        "error": batch.error,
        "local_links": batch.design.qr is not None and is_local(batch.site_url),
        "people": [
            {"name": c.name, "email": c.email, "status": c.status or ("" if valid_email(c.email) else "no valid email")}
            for c in batch.certificates
        ],
        "waiting": len(mailer.waiting(batch)),
    }


@router.post("/batches/{batch_id}/test")
def send_test(batch_id: str, request: Request, subject: str = Form(""), message: str = Form("")):
    """Email one certificate to the visitor's own address."""
    batch, account = find_batch(batch_id, request), signed_in_account(request)
    try:
        mailer.send_test(batch, account, subject, message)
    except google.SignInAgain as e:
        google.sign_out(batch.owner)
        raise HTTPException(401, str(e))
    except (mailer.MailError, google.GoogleError) as e:
        raise HTTPException(400, str(e))
    return {"sent_to": account.email}


@router.post("/batches/{batch_id}/send", status_code=202)
def send(batch_id: str, request: Request, subject: str = Form(""), message: str = Form("")):
    """Start emailing everyone in the batch who hasn't been sent their certificate."""
    batch, account = find_batch(batch_id, request), signed_in_account(request)
    try:
        mailer.start_sending(batch, account, subject, message)
    except mailer.MailError as e:
        raise HTTPException(400, str(e))
    return {"started": True}
