import os
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app import ai
from app.certificates import CertificateError, generate_certificates, load_template, read_names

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
def view():
    return FileResponse(STATIC_DIR / "index.html")


@app.post("/save")
def save(
    template: UploadFile | None = File(None),
    csv: UploadFile | None = File(None),
    name_x: int = Form(..., alias="nameX"),
    name_y: int = Form(..., alias="nameY"),
    font_size: int = Form(..., alias="fontSize"),
):
    if not template or not template.size:
        raise HTTPException(400, "Template image is required.")
    if not csv or not csv.size:
        raise HTTPException(400, "CSV file is required.")
    if name_x < 0 or name_y < 0:
        raise HTTPException(400, "Coordinates must be positive.")
    if not 1 <= font_size <= 200:
        raise HTTPException(400, "Font size must be between 1 and 200.")

    names = get_names(csv.file.read().decode("utf-8", errors="replace"))
    if not names:
        raise HTTPException(400, "CSV contains no student names.")

    try:
        zip_path = generate_certificates(template.file, names, name_x, name_y, font_size)
    except CertificateError as e:
        raise HTTPException(400, str(e))

    return FileResponse(zip_path, filename="certificates.zip")


def get_names(csv_text: str) -> list[str]:
    """Clean the names with Groq if a key is set; otherwise, or if that fails, read them plainly."""
    if os.getenv("GROQ_API_KEY"):
        try:
            names = ai.clean_names(csv_text)
            if names:
                return names
        except Exception as e:
            print(f"Groq name cleanup failed, reading the CSV plainly: {e}")
    return read_names(csv_text)


@app.post("/detect")
def detect(template: UploadFile | None = File(None)):
    """Ask Gemini where the name should go on the template."""
    if not template or not template.size:
        raise HTTPException(400, "Template image is required.")
    try:
        image = load_template(template.file)
    except CertificateError as e:
        raise HTTPException(400, str(e))
    if not os.getenv("GEMINI_API_KEY"):
        raise HTTPException(503, "AI detection isn't set up: add GEMINI_API_KEY to the .env file and restart the app.")

    try:
        position = ai.detect_name_position(image)
    except Exception as e:
        print(f"Gemini detection failed: {e}")
        raise HTTPException(502, "AI detection failed. Try again in a minute, or click the preview instead.")
    if position is None:
        raise HTTPException(422, "The AI couldn't find a place for the name. Click the preview instead.")
    return position
