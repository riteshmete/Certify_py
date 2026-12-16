import io
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.core import limits
from app.main import app
from app.services import ai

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
        box = {"font": "Lato", "color": "#000000"} | box

        def generate_content(**request):
            requests.append(request)
            return SimpleNamespace(parsed=ai.NameBox(**box))

        fake = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
        monkeypatch.setattr(ai.genai, "Client", lambda: fake)
        monkeypatch.setenv("GEMINI_API_KEY", "test")
        return requests

    return install


def test_detect_converts_box_to_pixels(fake_gemini):
    requests = fake_gemini(
        found=True, ymin=480, xmin=250, ymax=540, xmax=750, font="Great Vibes", color="#B08D57"
    )
    response = detect(png(1600, 1000))
    assert response.status_code == 200
    # Centre of the box: x = 500/1000 * 1600, y = 510/1000 * 1000; font size = 60/1000 * 1000.
    assert response.json() == {
        "x": 800, "y": 510, "font_size": 60, "name_width": 800, "font": "Great Vibes", "color": "#b08d57",
    }
    assert requests[0]["model"] == "gemini-3.5-flash"


def test_detect_ignores_styles_that_cannot_be_used(fake_gemini):
    fake_gemini(found=True, ymin=0, xmin=0, ymax=10, xmax=10, font="Comic Sans", color="gold")
    result = detect().json()
    assert (result["font"], result["color"]) == ("Lato", "#000000")


def test_detect_is_limited(fake_gemini):
    requests = fake_gemini(found=True, ymin=0, xmin=0, ymax=10, xmax=10)
    codes = [detect().status_code for _ in range(6)]
    assert codes == [200] * 5 + [429]
    assert "wait a minute" in detect().json()["detail"]
    assert len(requests) == 5  # Gemini wasn't asked again


def test_names_still_work_when_groq_is_used_up_for_today(fake_groq, monkeypatch):
    prompts = fake_groq(named(r1="Aarav Sharma"))
    monkeypatch.setattr(limits.groq_limit, "per_day", 1)
    for _ in range(2):
        response = client.post("/people", files={"csv": ("n.csv", "Name\naarav sharma\n")})
        assert response.status_code == 200
    assert response.json()["people"][0]["name"] == "aarav sharma"  # read plainly
    assert len(prompts) == 1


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
    """Make Groq answer with the given JSON; return the list of prompts it got."""
    prompts = []

    def install(answer=None, error=None):
        def create(**request):
            prompts.append(request["messages"][0]["content"])
            if error:
                raise error
            message = SimpleNamespace(content=json.dumps(answer))
            return SimpleNamespace(choices=[SimpleNamespace(message=message)])

        fake = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        monkeypatch.setattr(ai, "Groq", lambda: fake)
        monkeypatch.setenv("GROQ_API_KEY", "test")
        return prompts

    return install


def named(**rows):
    """Groq's answer for names, for example named(r1="Priya Patil")."""
    return {"people": [{"row": int(row[1:]), "name": name} for row, name in rows.items()]}


def test_clean_names_drops_names_not_in_their_row(fake_groq):
    fake_groq(named(r1="Priya Patil", r2="Rohan Pawar", r3="Priya Patil", r9="Rohan Pawar"))
    rows = [["Name"], ["PATIL", "priya"], ["Mr. rohan pawar"], ["neha joshi"]]
    assert ai.clean_names(rows) == {1: "Priya Patil", 2: "Rohan Pawar"}


def test_people_keep_their_own_email_and_groq_never_sees_it(fake_groq):
    # Groq answers out of order and skips the blank name.
    prompts = fake_groq(named(r4="Neha Joshi", r1="Aarav Sharma", r3="Priya Patil"))
    csv = "Email,Student\na@x.com,aarav SHARMA\nnobody@x.com,\np@x.com,PRIYA patil\nbad@,neha joshi\n"
    response = client.post("/people", files={"csv": ("n.csv", csv)})
    assert response.json()["people"] == [
        {"name": "Aarav Sharma", "email": "a@x.com"},
        {"name": "Priya Patil", "email": "p@x.com"},
        {"name": "Neha Joshi", "email": "bad@"},
    ]
    assert "@" not in prompts[0]


def test_draft_uses_groq(fake_groq):
    prompts = fake_groq({"subject": "Well done", "message": "Hi {name}, it is attached."})
    draft = client.post("/draft", data={"event": "Python Workshop", "tone": "formal"}).json()
    assert draft == {"subject": "Well done", "message": "Hi {name}, it is attached.", "ai": True}
    assert "Python Workshop" in prompts[0] and "formal" in prompts[0]


@pytest.mark.parametrize("groq", [
    {"error": RuntimeError("Groq is down")},
    {"answer": {"subject": "Hi", "message": "No placeholder"}},
    None,
])
def test_draft_falls_back_to_a_plain_email(fake_groq, groq):
    if groq:
        fake_groq(**groq)
    draft = client.post("/draft", data={"event": "Python Workshop"}).json()
    assert draft["ai"] is False
    assert "{name}" in draft["message"] and "Python Workshop" in draft["subject"]


def save_with_csv(csv_text):
    return client.post(
        "/save",
        data={"nameX": 400, "nameY": 300, "fontSize": 40},
        files={"template": ("t.png", png(800, 600)), "csv": ("n.csv", csv_text)},
    )


def zip_names(response):
    import zipfile
    return zipfile.ZipFile(io.BytesIO(response.content)).namelist()




def test_save_uses_groq_names(fake_groq):
    fake_groq(named(r1="Aarav Sharma", r2="Priya Patil"))
    response = save_with_csv("Roll,Student\n1,aarav SHARMA\n2,PRIYA patil\n")
    assert zip_names(response) == ["Aarav_Sharma_Certificate.png", "Priya_Patil_Certificate.png"]


def test_save_falls_back_when_groq_fails(fake_groq):
    fake_groq(error=RuntimeError("Groq is down"))
    response = save_with_csv("Name\nAarav Sharma\n")
    assert zip_names(response) == ["Aarav_Sharma_Certificate.png"]


def test_save_without_groq_key_reads_first_column():
    response = save_with_csv("Name,Email\nAarav Sharma,a@x.com\n")
    assert zip_names(response) == ["Aarav_Sharma_Certificate.png"]
