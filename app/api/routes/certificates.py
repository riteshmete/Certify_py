"""Designing and generating certificates."""

import csv as csv_module
import os
import secrets

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import TypeAdapter, ValidationError

from app.api.deps import can_use_groq, too_many, wait_a_minute
from app.core.limits import MAX_PEOPLE, detect_limit, generate_limit
from app.db import database
from app.models.design import COLOR, DEFAULT_FONT, FONTS, MAX_FONT_SIZE, Design, QrCode
from app.services import ai, mailer
from app.services.certificates import CertificateError, generate_certificates, load_template
from app.services.people import Person, match_emails, plain_names, read_rows, without_emails

router = APIRouter()


@router.get("/fonts")
def fonts():
    """The fonts to choose from, with what the page needs to preview them."""
    return {"fonts": [
        {"name": font.name, "url": f"/static/fonts/{font.file}", "cap_height": font.cap_height}
        for font in FONTS.values()
    ]}


@router.post("/detect")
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


@router.post("/people")
def people(request: Request, csv: UploadFile | None = File(None)):
    """Return the names and emails that would be used, so the user can check them."""
    if not csv or not csv.size:
        raise HTTPException(400, "CSV file is required.")
    return {"people": get_people(csv, request)}


def check_count(count: int) -> None:
    if count > MAX_PEOPLE:
        raise HTTPException(400, f"That's {count} people. Make up to {MAX_PEOPLE} certificates at a time: split the list.")


def get_people(csv: UploadFile, request: Request) -> list[Person]:
    """Read the CSV. Groq cleans the names if its key is set; emails never go to the AI."""
    try:
        rows = read_rows(csv.file.read().decode("utf-8-sig", errors="replace"))
    except csv_module.Error:
        raise HTTPException(400, "The CSV file can't be read.")
    check_count(sum(any(row) for row in rows) - 1)  # before the AI reads it; the first row is the header

    names = {}
    if can_use_groq(request):
        try:
            names = ai.clean_names(without_emails(rows))
        except Exception as e:
            print(f"Groq name cleanup failed, reading the CSV plainly: {e}")
    return match_emails(rows, names or plain_names(rows))


@router.post("/save")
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
    check_count(len(people))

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
