import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import app

client = TestClient(app)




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


def people(*names):
    return json.dumps([{"name": name} for name in names])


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
    name_area = image.crop((0, 0, 800, 400))  # leave out the QR code in the bottom-right corner
    left, top, right, bottom = name_area.point(lambda p: 255 - p).getbbox()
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


def test_people_lists_the_csv_names():
    response = client.post("/people", files={"csv": ("n.csv", b"Name\nAarav Sharma\nPriya Patil\n")})
    assert response.json() == {
        "people": [{"name": "Aarav Sharma", "email": ""}, {"name": "Priya Patil", "email": ""}]
    }


def test_save_uses_checked_names_instead_of_csv():
    response = save(people=people("Kunal More", "", "  Neha Joshi  "))
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    assert archive.namelist() == ["Kunal_More_Certificate.png", "Neha_Joshi_Certificate.png"]


def test_same_names_get_numbered_files():
    response = save(people=people("Priya Patil", "Priya Patil", "Priya Patil"))
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    assert archive.namelist() == [
        "Priya_Patil_Certificate.png",
        "Priya_Patil_2_Certificate.png",
        "Priya_Patil_3_Certificate.png",
    ]


def test_nothing_is_saved_on_disk():
    save()
    assert not Path("certificate_output").exists()


def test_certificates_get_an_id_qr_code_and_verify_page(fake_database):
    response = save(people=people("Priya Patil"))
    image = Image.open(zipfile.ZipFile(io.BytesIO(response.content)).open("Priya_Patil_Certificate.png"))
    # The QR code sits in the bottom-right corner of the 800x600 test template.
    corner = image.convert("L").crop((600, 400, 800, 600))
    assert corner.getextrema()[0] < 50  # it has dark QR squares

    (certificate_id,) = fake_database  # the one ID that was saved
    page = client.get(f"/verify/{certificate_id.lower()}")
    assert "Genuine certificate" in page.text and "Priya Patil" in page.text
    assert "Not found" in client.get("/verify/NOSUCHID").text


def test_save_reports_mysql_problems(monkeypatch):
    from app import database

    def broken(pairs):
        raise database.DatabaseError("Access denied")

    monkeypatch.setattr(database, "save_certificates", broken)
    response = save()
    assert response.status_code == 503
    assert "MYSQL_" in response.json()["detail"]
