import io
import zipfile

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import certificates
from app.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def output_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(certificates, "OUTPUT_DIR", tmp_path / "out")


def png():
    buffer = io.BytesIO()
    Image.new("RGB", (800, 600), "white").save(buffer, "PNG")
    return buffer.getvalue()


def save(template=None, csv=b"Name\nAarav Sharma\n\nPriya Patil,extra\n", **fields):
    data = {"nameX": 400, "nameY": 300, "fontSize": 40} | fields
    files = {
        "template": ("t.png", png() if template is None else template),
        "csv": ("n.csv", csv),
    }
    return client.post("/save", data=data, files=files)


def test_page_and_static_files():
    page = client.get("/view")
    assert page.status_code == 200
    assert "Generate Certificates" in page.text
    assert client.get("/static/style.css").status_code == 200
    assert client.get("/static/script.js").status_code == 200


def test_generates_centred_certificates_zip():
    response = save()
    assert response.status_code == 200
    assert 'filename="certificates.zip"' in response.headers["content-disposition"]
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    assert archive.namelist() == ["Aarav_Sharma_Certificate.png", "Priya_Patil_Certificate.png"]

    image = Image.open(archive.open("Aarav_Sharma_Certificate.png")).convert("L")
    assert image.size == (800, 600)
    left, top, right, bottom = image.point(lambda p: 255 - p).getbbox()
    assert abs((left + right) / 2 - 400) <= 3
    assert abs((top + bottom) / 2 - 300) <= 5


@pytest.mark.parametrize(
    "fields, message",
    [
        ({"template": b""}, "Template image is required."),
        ({"csv": b""}, "CSV file is required."),
        ({"template": b"not an image"}, "Invalid template image."),
        ({"csv": b"Name\n\n"}, "CSV contains no student names."),
        ({"nameX": -1}, "Coordinates must be positive."),
        ({"fontSize": 0}, "Font size must be between 1 and 200."),
        ({"fontSize": 201}, "Font size must be between 1 and 200."),
    ],
)
def test_rejects_bad_input(fields, message):
    response = save(**fields)
    assert response.status_code == 400
    assert response.json()["detail"] == message


def test_rejects_upload_over_50_mb():
    assert save(template=b"0" * (50 * 1024 * 1024 + 1)).status_code == 413


def test_home_redirects_to_form():
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == "/view"
