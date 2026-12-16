"""The pages people open: the form, and the one a QR code leads to."""

import html
import os
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

from app.core.config import STATIC_DIR
from app.db import database

router = APIRouter()


@router.get("/")
def home():
    return RedirectResponse("/view")


@router.get("/view")
def view(request: Request):
    # Uvicorn prints a 127.0.0.1 link, but Google sign-in needs the address in GOOGLE_REDIRECT_URI.
    home = urlsplit(os.getenv("GOOGLE_REDIRECT_URI", ""))
    if request.url.hostname == "127.0.0.1" and home.hostname == "localhost" and request.url.port == home.port:
        return RedirectResponse(f"{home.scheme}://{home.netloc}/view")
    return FileResponse(STATIC_DIR / "index.html")


@router.get("/verify/{certificate_id}", response_class=HTMLResponse)
def verify(certificate_id: str):
    """The page a certificate's QR code opens: says whether the certificate is genuine."""
    try:
        found = database.find_certificate(certificate_id.upper())
    except database.DatabaseError as e:
        print(f"MySQL error: {e}")
        raise HTTPException(503, "The certificate database isn't available right now.")
    if found:
        name, issued = found
        message = f"<h1>Genuine certificate</h1><p>Issued to <b>{html.escape(name)}</b> on {issued}.</p>"
    else:
        message = "<h1>Not found</h1><p>No certificate with this ID was issued by Certify.</p>"
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Verify certificate</title>
<link rel="stylesheet" href="/static/style.css"></head>
<body><form>{message}<p>Certificate ID: {html.escape(certificate_id.upper())}</p></form></body></html>"""
