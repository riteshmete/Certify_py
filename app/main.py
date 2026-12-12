from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.certificates import CertificateError, generate_certificates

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

    try:
        zip_path = generate_certificates(template.file, csv.file, name_x, name_y, font_size)
    except CertificateError as e:
        raise HTTPException(400, str(e))

    return FileResponse(zip_path, filename="certificates.zip")
