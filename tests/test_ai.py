import io
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import ai, certificates
from app.main import app

client = TestClient(app)


def png(width=1600, height=1000):
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(buffer, "PNG")
    return buffer.getvalue()


def detect(image=None):
    return client.post("/detect", files={"template": ("t.png", png() if image is None else image)})


@pytest.fixture
def fake_gemini(monkeypatch):
    """Make Gemini answer with the given box; return the list of requests it got."""
    requests = []

    def install(**box):
        def generate_content(**request):
            requests.append(request)
            return SimpleNamespace(parsed=ai.NameBox(**box))

        fake = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
        monkeypatch.setattr(ai.genai, "Client", lambda: fake)
        monkeypatch.setenv("GEMINI_API_KEY", "test")
        return requests

    return install


def test_detect_converts_box_to_pixels(fake_gemini):
    requests = fake_gemini(found=True, ymin=480, xmin=250, ymax=540, xmax=750)
    response = detect(png(1600, 1000))
    assert response.status_code == 200
    # Centre of the box: x = 500/1000 * 1600, y = 510/1000 * 1000; font size = 60/1000 * 1000.
    assert response.json() == {"x": 800, "y": 510, "font_size": 60}
    assert requests[0]["model"] == "gemini-3.5-flash"


def test_detect_sends_a_smaller_copy_of_large_images(fake_gemini):
    requests = fake_gemini(found=True, ymin=0, xmin=0, ymax=10, xmax=10)
    detect(png(6000, 3000))
    sent = Image.open(io.BytesIO(requests[0]["contents"][0].inline_data.data))
    assert sent.size == (2000, 1000)


def test_detect_reports_no_place_found(fake_gemini):
    fake_gemini(found=False, ymin=0, xmin=0, ymax=0, xmax=0)
    response = detect()
    assert response.status_code == 422
    assert "couldn't find a place" in response.json()["detail"]


def test_detect_reports_gemini_errors(monkeypatch):
    def broken():
        raise RuntimeError("quota exceeded")

    monkeypatch.setattr(ai.genai, "Client", broken)
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    response = detect()
    assert response.status_code == 502
    assert response.json()["detail"].startswith("AI detection failed. Try again")


def test_detect_without_key_or_template():
    assert detect().status_code == 503
    assert "GEMINI_API_KEY" in detect().json()["detail"]
    assert detect(b"").json()["detail"] == "Template image is required."
    assert detect(b"not an image").json()["detail"] == "Invalid template image."


@pytest.fixture
def fake_groq(monkeypatch):
    """Make Groq answer with the given names."""

    def install(names=None, error=None):
        def create(**request):
            if error:
                raise error
            message = SimpleNamespace(content=json.dumps({"names": names}))
            return SimpleNamespace(choices=[SimpleNamespace(message=message)])

        fake = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        monkeypatch.setattr(ai, "Groq", lambda: fake)
        monkeypatch.setenv("GROQ_API_KEY", "test")

    return install


def test_clean_names_drops_names_not_in_the_csv(fake_groq):
    fake_groq(["Priya Patil", "Rohan Pawar", "Invented Person"])
    assert ai.clean_names("Name\nPATIL, priya\nMr. rohan pawar\n") == ["Priya Patil", "Rohan Pawar"]


def save_with_csv(csv_text):
    return client.post(
        "/save",
        data={"nameX": 400, "nameY": 300, "fontSize": 40},
        files={"template": ("t.png", png(800, 600)), "csv": ("n.csv", csv_text)},
    )


def zip_names(response):
    import zipfile
    return zipfile.ZipFile(io.BytesIO(response.content)).namelist()


@pytest.fixture(autouse=True)
def output_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(certificates, "OUTPUT_DIR", tmp_path / "out")


def test_save_uses_groq_names(fake_groq):
    fake_groq(["Aarav Sharma", "Priya Patil"])
    response = save_with_csv("Roll,Student\n1,aarav SHARMA\n2,PRIYA patil\n")
    assert zip_names(response) == ["Aarav_Sharma_Certificate.png", "Priya_Patil_Certificate.png"]


def test_save_falls_back_when_groq_fails(fake_groq):
    fake_groq(error=RuntimeError("Groq is down"))
    response = save_with_csv("Name\nAarav Sharma\n")
    assert zip_names(response) == ["Aarav_Sharma_Certificate.png"]


def test_save_without_groq_key_reads_first_column():
    response = save_with_csv("Name,Email\nAarav Sharma,a@x.com\n")
    assert zip_names(response) == ["Aarav_Sharma_Certificate.png"]
