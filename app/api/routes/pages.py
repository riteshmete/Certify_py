"""The pages people open: home, the studio, and checking a certificate."""

import html
import os
from urllib.parse import quote, urlsplit

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

from app.api.layout import card_page
from app.core.config import STATIC_DIR
from app.db import database

router = APIRouter()


@router.get("/")
def home():
    return FileResponse(STATIC_DIR / "home.html")


@router.get("/view")
def view(request: Request):
    # Uvicorn prints a 127.0.0.1 link, but Google sign-in needs the address in GOOGLE_REDIRECT_URI.
    home = urlsplit(os.getenv("GOOGLE_REDIRECT_URI", ""))
    if request.url.hostname == "127.0.0.1" and home.hostname == "localhost" and request.url.port == home.port:
        return RedirectResponse(f"{home.scheme}://{home.netloc}/view")
    return FileResponse(STATIC_DIR / "index.html")


@router.get("/verify", response_class=HTMLResponse)
def verify_form(id: str = ""):
    """Asks for a certificate's ID, for people who can't scan its QR code."""
    if id.strip():
        return RedirectResponse("/verify/" + quote(id.strip().upper(), safe=""))
    return card_page("Verify a certificate", """<p class="number">Verification</p><h1>Verify a certificate</h1>
<p class="note">Enter the 8-character ID printed below the certificate's QR code.</p>
<form action="/verify"><label>Certificate ID
<input name="id" required maxlength="20" autocomplete="off" placeholder="3F9A1C2B"></label>
<button class="primary">Verify certificate</button></form>""")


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
        message = f"""<span class="badge" aria-hidden="true">✓</span><h1>Genuine certificate</h1>
<p>Issued to <b>{html.escape(name)}</b> on {issued}.</p>"""
    else:
        message = """<span class="badge bad" aria-hidden="true">✕</span><h1>Not found</h1>
<p>No certificate with this ID was issued by Certify.</p>"""
    return card_page("Verify certificate", f"""{message}
<p class="id">Certificate ID: {html.escape(certificate_id.upper())}</p>
<a class="button" href="/verify">Verify another certificate</a>""")
