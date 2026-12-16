from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import auth, certificates, emails, pages
from app.core.config import STATIC_DIR

MAX_REQUEST_SIZE = 50 * 1024 * 1024  # 50 MB

app = FastAPI(title="Certify")
app.mount("/static", StaticFiles(directory=STATIC_DIR))


@app.middleware("http")
async def limit_request_size(request: Request, call_next):
    content_length = request.headers.get("content-length", "")
    if content_length.isdigit() and int(content_length) > MAX_REQUEST_SIZE:
        return JSONResponse({"detail": "Upload exceeds the 50 MB limit."}, status_code=413)
    return await call_next(request)


for routes in (pages, certificates, emails, auth):
    app.include_router(routes.router)
