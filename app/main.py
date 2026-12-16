import csv as csv_module
import html
import ipaddress
import os
import secrets
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from pydantic import TypeAdapter, ValidationError

from app import ai, database, google, mailer
from app.certificates import Batch, CertificateError, generate_certificates, load_template
from app.design import COLOR, DEFAULT_FONT, FONTS, MAX_FONT_SIZE, Design, QrCode
from app.limits import Limit, detect_limit, generate_limit, groq_limit
from app.people import Person, match_emails, plain_names, read_rows, valid_email, without_emails

STATIC_DIR = Path(__file__).parent / "static"
MAX_REQUEST_SIZE = 50 * 1024 * 1024  # 50 MB

app = FastAPI(title="Certify")
app.mount("/static", StaticFiles(directory=STATIC_DIR))


@app.middleware("http")
async def limit_request_size(request: Request, call_next):
    content_length = request.headers.get("content-length", "")
    if content_length.isdigit() and int(content_length) > MAX_REQUEST_SIZE:
        return JSONResponse({"detail": "Upload exceeds the 50 MB limit."}, status_code=413)
    return await call_next(request)


@app.get("/")
def home():
    return RedirectResponse("/view")


@app.get("/view")
def view(request: Request):
    # Uvicorn prints a 127.0.0.1 link, but Google sign-in needs the address in GOOGLE_REDIRECT_URI.
    home = urlsplit(os.getenv("GOOGLE_REDIRECT_URI", ""))
    if request.url.hostname == "127.0.0.1" and home.hostname == "localhost" and request.url.port == home.port:
        return RedirectResponse(f"{home.scheme}://{home.netloc}/view")
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/fonts")
def fonts():
    """The fonts to choose from, with what the page needs to preview them."""
    return {"fonts": [
        {"name": font.name, "url": f"/static/fonts/{font.file}", "cap_height": font.cap_height}
        for font in FONTS.values()
    ]}


def too_many(limit: Limit, request: Request) -> str | None:
    """Count one use by this visitor. Returns "minute" or "day" if that is over the limit."""
    return limit.check(request.client.host if request.client else "")


def wait_a_minute() -> HTTPException:
    return HTTPException(429, "That's a lot of requests. Please wait a minute and try again.")


@app.post("/save")
def save(
    request: Request,
    template: UploadFile | None = File(None),
    csv: UploadFile | None = File(None),
    name_x: int = Form(..., alias="nameX"),
    name_y: int = Form(..., alias="nameY"),
    font_size: int = Form(..., alias="fontSize"),
    font: str = Form(DEFAULT_FONT),
    color: str = Form("#000000"),
    name_width: int = Form(0, alias="nameWidth"),
    qr: bool = Form(False),
    qr_x: int = Form(0, alias="qrX"),
    qr_y: int = Form(0, alias="qrY"),
    qr_size: int = Form(0, alias="qrSize"),
    checked_people: str = Form("", alias="people"),
):
    if not template or not template.size:
        raise HTTPException(400, "Template image is required.")
    if not csv or not csv.size:
        raise HTTPException(400, "CSV file is required.")
    if name_x < 0 or name_y < 0:
        raise HTTPException(400, "Coordinates must be positive.")
    if not 1 <= font_size <= MAX_FONT_SIZE:
        raise HTTPException(400, f"Font size must be between 1 and {MAX_FONT_SIZE}.")
    if font not in FONTS:
        raise HTTPException(400, "Choose a font from the list.")
    if not COLOR.fullmatch(color):
        raise HTTPException(400, "The colour must look like #1a2b3c.")
    if name_width < 0:
        raise HTTPException(400, "The name's width must be positive.")
    if qr and qr_size < 80:
        raise HTTPException(400, "The QR code must be at least 80 pixels wide, or phones can't scan it.")
    if too_many(generate_limit, request):
        raise wait_a_minute()

    # Use the people the user checked on the page; otherwise read them from the CSV.
    if checked_people:
        try:
            people = TypeAdapter(list[Person]).validate_json(checked_people)
        except ValidationError:
            raise HTTPException(400, "The list of people is not valid.")
        people = [Person(name=p.name.strip(), email=p.email.strip()) for p in people if p.name.strip()]
    else:
        people = get_people(csv, request)
    if not people:
        raise HTTPException(400, "CSV contains no student names.")

    try:
        design = Design(
            name_x, name_y, font_size, font, color, name_width, QrCode(qr_x, qr_y, qr_size) if qr else None
        )
        # The QR codes link back to this site.
        site_url = (os.getenv("SITE_URL") or str(request.base_url)).rstrip("/")
        zip_file, batch = generate_certificates(template.file, people, design, site_url)
    except CertificateError as e:
        raise HTTPException(400, str(e))
    except database.DatabaseError as e:
        print(f"MySQL error: {e}")
        raise HTTPException(503, "Couldn't save the certificate IDs to MySQL. Check the MYSQL_ settings in .env.")

    batch.owner = request.cookies.get("session") or secrets.token_urlsafe(32)
    mailer.remember(batch)
    response = Response(
        zip_file,
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="certificates.zip"', "X-Batch-ID": batch.id},
    )
    # Remembers which visitor this is, so only they can email these certificates.
    response.set_cookie(
        "session", batch.owner, httponly=True, samesite="lax",
        secure=os.getenv("GOOGLE_REDIRECT_URI", "").startswith("https:"),
    )
    return response


@app.post("/people")
def people(request: Request, csv: UploadFile | None = File(None)):
    """Return the names and emails that would be used, so the user can check them."""
    if not csv or not csv.size:
        raise HTTPException(400, "CSV file is required.")
    return {"people": get_people(csv, request)}


def get_people(csv: UploadFile, request: Request) -> list[Person]:
    """Read the CSV. Groq cleans the names if its key is set; emails never go to the AI."""
    try:
        rows = read_rows(csv.file.read().decode("utf-8-sig", errors="replace"))
    except csv_module.Error:
        raise HTTPException(400, "The CSV file can't be read.")

    names = {}
    if can_use_groq(request):
        try:
            names = ai.clean_names(without_emails(rows))
        except Exception as e:
            print(f"Groq name cleanup failed, reading the CSV plainly: {e}")
    return match_emails(rows, names or plain_names(rows))


def can_use_groq(request: Request) -> bool:
    """Whether to use Groq. Over the daily limit the app works without it, as if no key was set."""
    if not os.getenv("GROQ_API_KEY"):
        return False
    over = too_many(groq_limit, request)
    if over == "minute":
        raise wait_a_minute()
    return not over


@app.post("/draft")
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


def signed_in_account(request: Request) -> google.Account:
    account = google.find_account(request.cookies.get("session", ""))
    if not account:
        raise HTTPException(401, "Sign in with Google first.")
    return account


@app.get("/auth/google/account")
def google_account(request: Request):
    """Whether Google sign-in can be used, and the address signed in."""
    account = google.find_account(request.cookies.get("session", ""))
    return {"set_up": google.is_set_up(), "email": account.email if account else None}


@app.get("/auth/google/login")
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


@app.get("/auth/google/callback")
def google_callback(request: Request, state: str = "", code: str = "", error: str = ""):
    """Google sends the visitor back here after signing in."""
    if error or not code:
        return popup_page("You didn't sign in. You can close this window.", 400)
    try:
        account = google.finish_login(request.cookies.get("session", ""), state, code)
    except google.GoogleError as e:
        return popup_page(str(e), 400)
    return popup_page(f"Signed in as {account.email}. You can close this window.")


@app.post("/auth/google/logout")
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


def is_local(url: str) -> bool:
    """Whether the address only works on this computer or network."""
    host = urlsplit(url).hostname or "localhost"
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return host == "localhost"


@app.get("/batches/{batch_id}")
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


@app.post("/batches/{batch_id}/test")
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


@app.post("/batches/{batch_id}/send", status_code=202)
def send(batch_id: str, request: Request, subject: str = Form(""), message: str = Form("")):
    """Start emailing everyone in the batch who hasn't been sent their certificate."""
    batch, account = find_batch(batch_id, request), signed_in_account(request)
    try:
        mailer.start_sending(batch, account, subject, message)
    except mailer.MailError as e:
        raise HTTPException(400, str(e))
    return {"started": True}


@app.post("/detect")
def detect(request: Request, template: UploadFile | None = File(None)):
    """Ask Gemini where the name should go on the template, and how it should look."""
    if not template or not template.size:
        raise HTTPException(400, "Template image is required.")
    try:
        image = load_template(template.file)
    except CertificateError as e:
        raise HTTPException(400, str(e))
    if not os.getenv("GEMINI_API_KEY"):
        raise HTTPException(503, "AI detection isn't set up: add GEMINI_API_KEY to the .env file and restart the app.")

    over = too_many(detect_limit, request)
    if over == "day":
        raise HTTPException(429, "The AI has reached its limit for today. Click the preview to place the name instead.")
    if over:
        raise wait_a_minute()

    try:
        position = ai.detect_name_position(image)
    except Exception as e:
        print(f"Gemini detection failed: {e}")
        raise HTTPException(502, "AI detection failed. Try again in a minute, or click the preview instead.")
    if position is None:
        raise HTTPException(422, "The AI couldn't find a place for the name. Click the preview instead.")
    return position


@app.get("/verify/{certificate_id}", response_class=HTMLResponse)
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
