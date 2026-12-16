import io
import json
import smtplib
import threading
import time
import zipfile

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import database, mailer
from app.main import app

client = TestClient(app)

MESSAGE = {"subject": "For {name}", "message": "Hi {name}, well done!", "password": "let-me-send"}


class FakeGmail:
    """Stands in for smtplib.SMTP_SSL and keeps the emails it is given."""

    def __init__(self):
        self.sent = []
        self.errors = {}  # address: the error to raise when emailing it
        self.login_error = None
        self.gate = threading.Event()  # clear it to hold emails back
        self.gate.set()

    def __call__(self, *args, **kwargs):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def close(self):
        pass

    def login(self, user, password):
        assert password == "abcdefgh"
        if self.login_error:
            raise self.login_error

    def send_message(self, email):
        self.gate.wait(5)
        if email["To"] in self.errors:
            raise self.errors[email["To"]]
        self.sent.append(email)

    @property
    def addresses(self):
        return [email["To"] for email in self.sent]


@pytest.fixture
def gmail(monkeypatch):
    fake = FakeGmail()
    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", fake)
    monkeypatch.setenv("GMAIL_ADDRESS", "me@gmail.com")
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "abcd efgh")
    monkeypatch.setenv("SEND_PASSWORD", "let-me-send")
    return fake


def make(*people):
    """Generate certificates for (name, email) pairs. Return the batch's URL and the ZIP."""
    buffer = io.BytesIO()
    Image.new("RGB", (800, 600), "white").save(buffer, "PNG")
    response = client.post(
        "/save",
        data={"nameX": 400, "nameY": 300, "fontSize": 40,
              "people": json.dumps([{"name": name, "email": email} for name, email in people])},
        files={"template": ("t.png", buffer.getvalue()), "csv": ("n.csv", b"unused")},
    )
    assert response.status_code == 200
    return f"/batches/{response.headers['x-batch-id']}", zipfile.ZipFile(io.BytesIO(response.content))


def finished(url):
    for _ in range(200):
        status = client.get(url).json()
        if not status["sending"]:
            return status
        time.sleep(0.02)
    raise AssertionError("Sending never finished.")


def statuses(status):
    return [person["status"] for person in status["people"]]


def test_everyone_gets_their_own_certificate(gmail, monkeypatch):
    saved = []
    monkeypatch.setattr(database, "save_email", lambda *row: saved.append(row[1:]))
    url, archive = make(("Priya Patil", "p1@x.com"), ("Aarav Sharma", ""), ("Priya Patil", "p2@x.com"))
    assert client.post(url + "/send", data=MESSAGE).status_code == 202
    assert statuses(finished(url)) == ["sent", "no valid email", "sent"]
    assert saved == [("p1@x.com", "sent"), ("p2@x.com", "sent")]

    assert gmail.addresses == ["p1@x.com", "p2@x.com"]
    for email, filename in zip(gmail.sent, ["Priya_Patil_Certificate.png", "Priya_Patil_2_Certificate.png"]):
        assert email["Subject"] == "For Priya Patil"
        assert email.get_body().get_content().strip() == "Hi Priya Patil, well done!"
        (attachment,) = email.iter_attachments()
        assert attachment.get_filename() == filename
        assert attachment.get_content() == archive.read(filename)  # the same one as in the ZIP


def test_retry_only_emails_the_failures(gmail):
    url, _ = make(("A", "a@x.com"), ("B", "b@x.com"), ("C", "c@x.com"))
    gmail.errors["b@x.com"] = smtplib.SMTPRecipientsRefused({})
    client.post(url + "/send", data=MESSAGE)
    assert statuses(finished(url)) == ["sent", "failed", "sent"]

    gmail.errors.clear()
    client.post(url + "/send", data=MESSAGE)
    assert statuses(finished(url)) == ["sent", "sent", "sent"]
    assert gmail.addresses == ["a@x.com", "c@x.com", "b@x.com"]
    assert client.post(url + "/send", data=MESSAGE).json()["detail"] == "There is nobody left to email."


def test_sending_stops_when_gmail_refuses(gmail):
    url, _ = make(("A", "a@x.com"), ("B", "b@x.com"), ("C", "c@x.com"))
    gmail.errors["b@x.com"] = smtplib.SMTPDataError(550, b"Daily limit exceeded")
    client.post(url + "/send", data=MESSAGE)
    status = finished(url)
    assert statuses(status) == ["sent", "failed", ""]
    assert status["waiting"] == 2
    assert "daily limit" in status["error"]


def test_second_click_does_not_send_twice(gmail):
    url, _ = make(("A", "a@x.com"))
    gmail.gate.clear()
    client.post(url + "/send", data=MESSAGE)
    second = client.post(url + "/send", data=MESSAGE)
    gmail.gate.set()
    assert second.json()["detail"] == "These emails are already being sent."
    finished(url)
    assert gmail.addresses == ["a@x.com"]


def test_sent_email_stays_sent_when_mysql_fails(gmail, monkeypatch):
    def broken(*row):
        raise database.DatabaseError("MySQL is down")

    monkeypatch.setattr(database, "save_email", broken)
    url, _ = make(("A", "a@x.com"), ("B", "b@x.com"))
    client.post(url + "/send", data=MESSAGE)
    assert statuses(finished(url)) == ["sent", "sent"]


def test_test_email_only_goes_to_the_sender(gmail):
    url, _ = make(("Priya Patil", "p@x.com"))
    assert client.post(url + "/test", data=MESSAGE).json() == {"sent_to": "me@gmail.com"}
    assert gmail.addresses == ["me@gmail.com"]
    assert statuses(client.get(url).json()) == [""]


def test_wrong_gmail_login_is_explained(gmail):
    gmail.login_error = smtplib.SMTPAuthenticationError(535, b"Bad credentials")
    url, _ = make(("A", "a@x.com"))
    assert "GMAIL_APP_PASSWORD" in client.post(url + "/test", data=MESSAGE).json()["detail"]
    client.post(url + "/send", data=MESSAGE)
    assert "GMAIL_APP_PASSWORD" in finished(url)["error"]


@pytest.mark.parametrize("fields, code, text", [
    ({"password": "wrong"}, 403, "Wrong sending password."),
    ({"subject": " "}, 400, "Write a subject"),
    ({"message": "Hi {nmae}"}, 400, "Remove {nmae}"),
])
def test_bad_messages_are_not_sent(gmail, fields, code, text):
    url, _ = make(("A", "a@x.com"))
    for action in ("/test", "/send"):
        response = client.post(url + action, data=MESSAGE | fields)
        assert response.status_code == code
        assert text in response.json()["detail"]
    assert gmail.sent == []


def test_sending_needs_settings_and_a_known_batch(gmail, monkeypatch):
    assert client.post("/batches/nope/send", data=MESSAGE).status_code == 404
    monkeypatch.delenv("SEND_PASSWORD")
    assert client.post("/batches/nope/send", data=MESSAGE).status_code == 503


def test_site_url_is_used_for_qr_codes(monkeypatch):
    monkeypatch.setenv("SITE_URL", "http://localhost:8080/")
    url, _ = make(("A", "a@x.com"))
    assert client.get(url).json()["local_links"] is True
    monkeypatch.setenv("SITE_URL", "https://certify.example.com/")
    url, _ = make(("A", "a@x.com"))
    assert client.get(url).json()["local_links"] is False


def test_only_the_latest_batches_are_kept():
    urls = [make(("A", "a@x.com"))[0] for _ in range(mailer.MAX_BATCHES + 1)]
    assert client.get(urls[0]).status_code == 404
    assert client.get(urls[-1]).status_code == 200
