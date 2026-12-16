import io
import json
import threading
import time
import zipfile
from email import message_from_bytes, policy
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
from fastapi.testclient import TestClient
from PIL import Image

from app.db import database
from app.main import app
from app.services import google, mailer

HOME = "http://localhost:8000"
MESSAGE = {"subject": "For {name}", "message": "Hi {name}, well done!"}


def reply(status=200, **body):
    return SimpleNamespace(
        ok=status < 400, status_code=status, text=json.dumps(body), json=lambda: body, raise_for_status=lambda: None
    )


class FakeGoogle:
    """Stands in for Google's servers and keeps the emails it is given."""

    def __init__(self):
        self.sent = []
        self.errors = {}  # address: the reply, or the exception, when emailing it
        self.scope = f"openid email {google.SEND_SCOPE}"
        self.token_request = None
        self.revoked = []
        self.gate = threading.Event()  # clear it to hold emails back
        self.gate.set()

    def get(self, url, headers, **kwargs):
        assert url == google.USER_URL and headers["Authorization"] == "Bearer the-token"
        return reply(email="me@gmail.com")

    def post(self, url, data, headers=None, **kwargs):
        if url == google.TOKEN_URL:
            self.token_request = data
            return reply(access_token="the-token", expires_in=3600, scope=self.scope)
        if url == google.REVOKE_URL:
            self.revoked.append(data["token"])
            return reply()
        assert url == google.SEND_URL and headers["Authorization"] == "Bearer the-token"
        self.gate.wait(5)
        email = message_from_bytes(data, policy=policy.default)
        error = self.errors.get(email["To"])
        if isinstance(error, Exception):
            raise error
        if error:
            return error
        self.sent.append(email)
        return reply(id="1")

    @property
    def addresses(self):
        return [email["To"] for email in self.sent]


@pytest.fixture
def fake_google(monkeypatch):
    fake = FakeGoogle()
    monkeypatch.setattr(google.requests, "post", fake.post)
    monkeypatch.setattr(google.requests, "get", fake.get)
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "client-id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "client-secret")
    monkeypatch.setenv("GOOGLE_REDIRECT_URI", HOME + "/auth/google/callback")
    return fake


@pytest.fixture
def client():
    return TestClient(app, base_url=HOME)


def make(client, *people):
    """Generate certificates for (name, email) pairs. Return the batch's URL and the ZIP."""
    buffer = io.BytesIO()
    Image.new("RGB", (800, 600), "white").save(buffer, "PNG")
    response = client.post(
        "/save",
        data={"nameX": 400, "nameY": 300, "fontSize": 40, "qr": True, "qrX": 700, "qrY": 500, "qrSize": 100,
              "people": json.dumps([{"name": name, "email": email} for name, email in people])},
        files={"template": ("t.png", buffer.getvalue()), "csv": ("n.csv", b"unused")},
    )
    assert response.status_code == 200
    return f"/batches/{response.headers['x-batch-id']}", zipfile.ZipFile(io.BytesIO(response.content))


def start_sign_in(client):
    """Click the sign-in button. Return what Google is asked for."""
    response = client.get("/auth/google/login", follow_redirects=False)
    assert response.status_code == 307 and response.headers["location"].startswith(google.LOGIN_URL)
    return {key: value[0] for key, value in parse_qs(urlsplit(response.headers["location"]).query).items()}


def sign_in(client):
    state = start_sign_in(client)["state"]
    return client.get("/auth/google/callback", params={"state": state, "code": "the-code"})


def finished(client, url):
    for _ in range(200):
        status = client.get(url).json()
        if not status["sending"]:
            return status
        time.sleep(0.02)
    raise AssertionError("Sending never finished.")


def statuses(status):
    return [person["status"] for person in status["people"]]


def signed_in_as(client):
    return client.get("/auth/google/account").json()["email"]


# ---------- Signing in ----------

def test_sign_in_and_out(fake_google, client):
    make(client, ("A", "a@x.com"))
    assert client.get("/auth/google/account").json() == {"set_up": True, "email": None}
    asked = start_sign_in(client)
    assert asked["scope"] == f"openid email {google.SEND_SCOPE}"  # sending only, no reading
    assert asked["redirect_uri"] == HOME + "/auth/google/callback"

    assert "Signed in as me@gmail.com" in sign_in(client).text
    assert fake_google.token_request["code"] == "the-code"
    assert signed_in_as(client) == "me@gmail.com"

    client.post("/auth/google/logout")
    assert signed_in_as(client) is None
    assert fake_google.revoked == ["the-token"]


def test_sign_in_must_finish_in_the_browser_that_started_it(fake_google, client):
    make(client, ("A", "a@x.com"))
    other = TestClient(app, base_url=HOME)
    make(other, ("B", "b@x.com"))
    state = start_sign_in(client)["state"]
    assert other.get("/auth/google/callback", params={"state": state, "code": "x"}).status_code == 400
    assert signed_in_as(other) is None and signed_in_as(client) is None
    assert fake_google.token_request is None


def test_sign_in_link_works_only_once(fake_google, client):
    make(client, ("A", "a@x.com"))
    params = {"state": start_sign_in(client)["state"], "code": "x"}
    assert client.get("/auth/google/callback", params=params).status_code == 200
    assert client.get("/auth/google/callback", params=params).status_code == 400


def test_unticking_the_send_permission_is_explained(fake_google, client):
    fake_google.scope = "openid email"
    make(client, ("A", "a@x.com"))
    assert "tick the box" in sign_in(client).text
    assert signed_in_as(client) is None


def test_cancelled_sign_in(fake_google, client):
    page = client.get("/auth/google/callback", params={"error": "access_denied"})
    assert page.status_code == 400 and "didn&#x27;t sign in" in page.text


def test_sign_in_explains_the_wrong_address(fake_google):
    client = TestClient(app, base_url="http://localhost:8080")
    make(client, ("A", "a@x.com"))
    page = client.get("/auth/google/login", follow_redirects=False)
    assert page.status_code == 400 and "Open Certify at http://localhost:8000" in page.text


def test_page_moves_to_the_sign_in_address(fake_google, client):
    local = TestClient(app, base_url="http://127.0.0.1:8000")
    assert local.get("/view", follow_redirects=False).headers["location"] == HOME + "/view"
    assert client.get("/view", follow_redirects=False).status_code == 200
    other_port = TestClient(app, base_url="http://127.0.0.1:8080")
    assert other_port.get("/view", follow_redirects=False).status_code == 200


def test_without_google_settings(client):
    make(client, ("A", "a@x.com"))  # making certificates still works
    assert client.get("/auth/google/account").json() == {"set_up": False, "email": None}
    assert client.get("/auth/google/login").status_code == 503


def test_sign_in_expires(fake_google, client):
    make(client, ("A", "a@x.com"))
    sign_in(client)
    for account in google.accounts.values():
        account.expires = time.time() - 1
    assert signed_in_as(client) is None


# ---------- Sending ----------

def test_everyone_gets_their_own_certificate(fake_google, client, monkeypatch):
    saved = []
    monkeypatch.setattr(database, "save_email", lambda *row: saved.append(row[1:]))
    url, archive = make(client, ("Priya Patil", "p1@x.com"), ("Aarav Sharma", ""), ("Priya Patil", "p2@x.com"))
    sign_in(client)
    assert client.post(url + "/send", data=MESSAGE).status_code == 202
    assert statuses(finished(client, url)) == ["sent", "no valid email", "sent"]
    assert saved == [("p1@x.com", "sent"), ("p2@x.com", "sent")]

    assert fake_google.addresses == ["p1@x.com", "p2@x.com"]
    for email, filename in zip(fake_google.sent, ["Priya_Patil_Certificate.png", "Priya_Patil_2_Certificate.png"]):
        assert email["From"] == "me@gmail.com"
        assert email["Subject"] == "For Priya Patil"
        assert email.get_body().get_content().strip() == "Hi Priya Patil, well done!"
        (attachment,) = email.iter_attachments()
        assert attachment.get_filename() == filename
        assert attachment.get_content() == archive.read(filename)  # the same one as in the ZIP


def test_retry_only_emails_the_failures(fake_google, client):
    url, _ = make(client, ("A", "a@x.com"), ("B", "b@x.com"), ("C", "c@x.com"))
    sign_in(client)
    fake_google.errors["b@x.com"] = reply(400, error="Invalid To header")
    client.post(url + "/send", data=MESSAGE)
    assert statuses(finished(client, url)) == ["sent", "failed", "sent"]

    fake_google.errors.clear()
    client.post(url + "/send", data=MESSAGE)
    assert statuses(finished(client, url)) == ["sent", "sent", "sent"]
    assert fake_google.addresses == ["a@x.com", "c@x.com", "b@x.com"]
    assert client.post(url + "/send", data=MESSAGE).json()["detail"] == "There is nobody left to email."


@pytest.mark.parametrize("error, text", [
    (reply(429, error="rateLimitExceeded"), "sending limit"),
    (reply(403, error="accessNotConfigured"), "Gmail API isn't turned on"),
    (requests.ConnectionError(), "check your Sent folder"),
])
def test_sending_stops_when_the_rest_would_fail_too(fake_google, client, error, text):
    url, _ = make(client, ("A", "a@x.com"), ("B", "b@x.com"), ("C", "c@x.com"))
    sign_in(client)
    fake_google.errors["b@x.com"] = error
    client.post(url + "/send", data=MESSAGE)
    status = finished(client, url)
    assert statuses(status) == ["sent", "failed", ""]
    assert status["waiting"] == 2
    assert text in status["error"]


def test_ended_sign_in_asks_to_sign_in_again(fake_google, client):
    url, _ = make(client, ("A", "a@x.com"))
    sign_in(client)
    fake_google.errors["a@x.com"] = reply(401)
    client.post(url + "/send", data=MESSAGE)
    assert "Sign in again" in finished(client, url)["error"]
    assert signed_in_as(client) is None


def test_second_click_does_not_send_twice(fake_google, client):
    url, _ = make(client, ("A", "a@x.com"))
    sign_in(client)
    fake_google.gate.clear()
    client.post(url + "/send", data=MESSAGE)
    second = client.post(url + "/send", data=MESSAGE)
    fake_google.gate.set()
    assert second.json()["detail"] == "These emails are already being sent."
    finished(client, url)
    assert fake_google.addresses == ["a@x.com"]


def test_sent_email_stays_sent_when_mysql_fails(fake_google, client, monkeypatch):
    def broken(*row):
        raise database.DatabaseError("MySQL is down")

    monkeypatch.setattr(database, "save_email", broken)
    url, _ = make(client, ("A", "a@x.com"), ("B", "b@x.com"))
    sign_in(client)
    client.post(url + "/send", data=MESSAGE)
    assert statuses(finished(client, url)) == ["sent", "sent"]


def test_test_email_only_goes_to_the_sender(fake_google, client):
    url, _ = make(client, ("Priya Patil", "p@x.com"))
    sign_in(client)
    assert client.post(url + "/test", data=MESSAGE).json() == {"sent_to": "me@gmail.com"}
    assert fake_google.addresses == ["me@gmail.com"]
    assert statuses(client.get(url).json()) == [""]


@pytest.mark.parametrize("fields, text", [
    ({"subject": " "}, "Write a subject"),
    ({"message": "Hi {nmae}"}, "Remove {nmae}"),
])
def test_bad_messages_are_not_sent(fake_google, client, fields, text):
    url, _ = make(client, ("A", "a@x.com"))
    sign_in(client)
    for action in ("/test", "/send"):
        response = client.post(url + action, data=MESSAGE | fields)
        assert response.status_code == 400 and text in response.json()["detail"]
    assert fake_google.sent == []


def test_sending_needs_sign_in(fake_google, client):
    url, _ = make(client, ("A", "a@x.com"))
    for action in ("/test", "/send"):
        assert client.post(url + action, data=MESSAGE).status_code == 401
    assert fake_google.sent == []


def test_other_visitors_cannot_see_or_send_a_batch(fake_google, client):
    url, _ = make(client, ("A", "a@x.com"))
    other = TestClient(app, base_url=HOME)
    make(other, ("B", "b@x.com"))
    sign_in(other)
    assert other.get(url).status_code == 404
    assert other.post(url + "/send", data=MESSAGE).status_code == 404
    assert TestClient(app, base_url=HOME).get(url).status_code == 404
    assert fake_google.sent == []


def test_site_url_is_used_for_qr_codes(client, monkeypatch):
    monkeypatch.setenv("SITE_URL", "https://certify.example.com/")
    url, _ = make(client, ("A", "a@x.com"))
    assert client.get(url).json()["local_links"] is False
    monkeypatch.delenv("SITE_URL")
    url, _ = make(client, ("A", "a@x.com"))
    assert client.get(url).json()["local_links"] is True


def test_old_batches_are_dropped(client, monkeypatch):
    monkeypatch.setattr(mailer, "MAX_BATCHES", 2)
    first, _ = make(client, ("A", "a@x.com"))
    second, _ = make(client, ("A", "a@x.com"))  # replaces this visitor's first one
    assert client.get(first).status_code == 404 and client.get(second).status_code == 200
    for _ in range(2):
        make(TestClient(app, base_url=HOME), ("B", "b@x.com"))
    assert client.get(second).status_code == 404
    assert len(mailer.batches) == 2
