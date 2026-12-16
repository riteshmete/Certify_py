"""Signing in with Google."""

import html
import os
from urllib.parse import urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.services import google

router = APIRouter()


@router.get("/auth/google/account")
def google_account(request: Request):
    """Whether Google sign-in can be used, and the address signed in."""
    account = google.find_account(request.cookies.get("session", ""))
    return {"set_up": google.is_set_up(), "email": account.email if account else None}


@router.get("/auth/google/login")
def google_login(request: Request):
    """Send the visitor to Google to sign in. Opens in a popup."""
    if not google.is_set_up():
        return popup_page("Google sign-in isn't set up. Add the GOOGLE_ settings to .env and restart.", 503)
    session = request.cookies.get("session")
    if not session:
        return popup_page("Generate the certificates first, then sign in.", 400)
    # Google returns to GOOGLE_REDIRECT_URI, which only works if the page is open at the same address.
    home = urlsplit(os.environ["GOOGLE_REDIRECT_URI"])
    if request.url.netloc != home.netloc:
        return popup_page(f"Open Certify at {home.scheme}://{home.netloc} to sign in with Google.", 400)
    return RedirectResponse(google.start_login(session))


@router.get("/auth/google/callback")
def google_callback(request: Request, state: str = "", code: str = "", error: str = ""):
    """Google sends the visitor back here after signing in."""
    if error or not code:
        return popup_page("You didn't sign in. You can close this window.", 400)
    try:
        account = google.finish_login(request.cookies.get("session", ""), state, code)
    except google.GoogleError as e:
        return popup_page(str(e), 400)
    return popup_page(f"Signed in as {account.email}. You can close this window.")


@router.post("/auth/google/logout")
def google_logout(request: Request):
    google.sign_out(request.cookies.get("session", ""))
    return {"email": None}


def popup_page(message: str, status: int = 200) -> HTMLResponse:
    """A page for the sign-in popup. On success it tells the main page and closes itself."""
    script = '<script src="/static/signed-in.js"></script>' if status == 200 else ""
    return HTMLResponse(f"""<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Google sign-in</title>
<link rel="stylesheet" href="/static/style.css"></head>
<body><form><p>{html.escape(message)}</p></form>{script}</body></html>""", status)
