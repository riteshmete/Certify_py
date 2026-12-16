import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.core.limits import DAY, MAX_PEOPLE, Limit
from app.main import app
from app.models.design import FONTS, Design
from app.services import certificates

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
    assert "Generate certificates" in page.text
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
        ({"nameX": 800}, "The name's position is outside the template."),
        ({"font": "../../etc/passwd"}, "Choose a font from the list."),
        ({"color": "red"}, "The colour must look like #1a2b3c."),
        ({"qr": True, "qrSize": 20}, "The QR code must be at least 80 pixels wide, or phones can't scan it."),
    ],
)
def test_rejects_bad_input(fields, message):
    response = save(**fields)
    assert response.status_code == 400
    assert response.json()["detail"] == message


def test_rejects_upload_over_50_mb():
    assert save(template=b"0" * (50 * 1024 * 1024 + 1)).status_code == 413


def test_home_page_leads_to_the_studio():
    page = client.get("/")
    assert page.status_code == 200
    assert 'href="/view"' in page.text and 'href="/verify"' in page.text


def test_verify_by_typing_the_id(fake_database):
    assert "Verify a certificate" in client.get("/verify").text
    fake_database["3F9A1C2B"] = "Priya <b>Patil"
    page = client.get("/verify", params={"id": " 3f9a1c2b "})
    assert "Genuine certificate" in page.text and "Priya &lt;b&gt;Patil" in page.text
    assert "<script>" not in client.get("/verify/<script>").text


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
    response = save(people=people("Priya Patil"), qr=True, qrX=700, qrY=500, qrSize=100)
    image = Image.open(zipfile.ZipFile(io.BytesIO(response.content)).open("Priya_Patil_Certificate.png"))
    # The box is 100 wide and 114 tall, centred on (700, 500).
    outside = image.convert("L")
    box = outside.crop((650, 443, 750, 557))
    assert box.getextrema()[0] < 50  # it has dark QR squares
    assert box.crop((0, 95, 100, 114)).getextrema()[0] < 50  # and the ID under them
    outside.paste(255, (650, 443, 750, 557))
    assert outside.crop((400, 350, 800, 600)).getextrema()[0] == 255  # nothing outside the box

    (certificate_id,) = fake_database  # the one ID that was saved
    page = client.get(f"/verify/{certificate_id.lower()}")
    assert "Genuine certificate" in page.text and "Priya Patil" in page.text
    assert "Not found" in client.get("/verify/NOSUCHID").text


def test_no_qr_code_unless_asked(fake_database):
    response = save(people=people("Priya Patil"))
    image = Image.open(zipfile.ZipFile(io.BytesIO(response.content)).open("Priya_Patil_Certificate.png"))
    assert image.convert("L").crop((0, 350, 800, 600)).getextrema()[0] == 255  # blank below the name
    assert fake_database == {}


def test_qr_code_stays_on_the_template():
    template = Image.new("RGB", (800, 600), "red")
    for x, y, corner in [(0, 0, (0, 0)), (5000, 5000, (799, 599))]:
        certificate = template.copy()
        certificates.add_qr_code(certificate, certificates.QrCode(x, y, 100), "3F9A1C2B", "http://x/verify/3F9A1C2B")
        assert certificate.getpixel(corner) == (255, 255, 255)
        left, top, right, bottom = certificate.getchannel("G").getbbox()
        assert (right - left, bottom - top) == (100, 114)


def test_fonts_for_the_preview_can_be_downloaded():
    fonts = client.get("/fonts").json()["fonts"]
    assert [font["name"] for font in fonts] == list(FONTS)
    assert all(client.get(font["url"]).status_code == 200 for font in fonts)


@pytest.mark.parametrize("font", FONTS)
def test_long_names_shrink_to_fit_in_the_chosen_colour(font):
    design = Design(400, 300, 60, font, "#ff0000", name_width=300)
    name = "Venkatanarasimharajuvaripeta Subramaniam"
    assert certificates.fit_font("Al", design, 800).size == 60  # short names keep their size
    assert certificates.fit_font(name, design, 800).getlength(name) <= 300
    near_edge = Design(60, 300, 60, font)
    assert certificates.fit_font(name, near_edge, 800).getlength(name) <= 120

    image = Image.open(io.BytesIO(certificates.create_certificate(
        Image.new("RGB", (800, 600), "white"), design, name, "ID", "url"
    )))
    red, green, _ = image.getextrema()
    assert red == (255, 255) and green[0] < 60  # thin strokes are softened, so not exactly 0


def test_limits(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr("app.core.limits.time.time", lambda: now[0])
    limit = Limit(per_minute=2, per_day=3, everyone_per_day=4)
    assert [limit.check("a") for _ in range(3)] == [None, None, "minute"]
    now[0] += 61
    assert [limit.check("a") for _ in range(2)] == [None, "day"]
    assert [limit.check("b") for _ in range(2)] == [None, "day"]  # everyone together is at 4
    now[0] += DAY + 1
    assert limit.check("b") is None


def test_save_reports_mysql_problems(monkeypatch):
    from app.db import database

    def broken(pairs):
        raise database.DatabaseError("Access denied")

    monkeypatch.setattr(database, "save_certificates", broken)
    response = save(qr=True, qrX=700, qrY=500, qrSize=100)
    assert response.status_code == 503
    assert "MYSQL_" in response.json()["detail"]


def test_sample_csv_works():
    sample = client.get("/static/sample.csv")
    assert sample.status_code == 200
    people = client.post("/people", files={"csv": ("sample.csv", sample.content, "text/csv")}).json()["people"]
    assert people[0] == {"name": "Priya Patil", "email": "priya@example.com"}
    assert len(people) == 3


def test_too_many_people_are_refused(monkeypatch):
    monkeypatch.setattr(certificates.Batch, "draw", lambda batch, certificate: b"png")  # quicker
    names = [f"Person {i}" for i in range(MAX_PEOPLE + 1)]
    for count, status in ((MAX_PEOPLE, 200), (MAX_PEOPLE + 1, 400)):
        csv = "\n".join(["Name", *names[:count], "", ""]).encode()  # empty lines don't count
        assert client.post("/people", files={"csv": ("n.csv", csv)}).status_code == status
        assert save(csv=csv).status_code == status
        assert save(people=people(*names[:count])).status_code == status


def test_too_big_templates_are_refused():
    def image(width, height):
        buffer = io.BytesIO()
        Image.new("RGB", (width, height), "white").save(buffer, "PNG")
        return buffer.getvalue()

    assert save(template=image(2500, 600)).status_code == 200
    assert "2501 × 600 pixels" in save(template=image(2501, 600)).json()["detail"]
    assert "2501 pixels" in save(template=image(600, 2501)).json()["detail"]
    assert "up to 10 MB" in save(template=png() + b"0" * 10 * 1024 * 1024).json()["detail"]
