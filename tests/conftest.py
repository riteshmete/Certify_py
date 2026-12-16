import pytest


@pytest.fixture(autouse=True)
def no_real_ai(monkeypatch):
    """Tests never call Gemini or Groq unless a test puts in a fake."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)


@pytest.fixture(autouse=True)
def fresh_limits():
    """Every test starts with no uses counted."""
    from app.core import limits

    for limit in (limits.detect_limit, limits.groq_limit, limits.generate_limit):
        limit.reset()


@pytest.fixture(autouse=True)
def no_real_email(monkeypatch):
    """Tests never connect to Google unless a test puts in a fake."""
    from app.services import google, mailer

    def blocked(*args, **kwargs):
        raise AssertionError("A test tried to connect to Google.")

    monkeypatch.setattr(google.requests, "post", blocked)
    monkeypatch.setattr(google.requests, "get", blocked)
    for store in (google.accounts, google.logins, mailer.batches):
        store.clear()
    for key in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REDIRECT_URI", "SITE_URL"):
        monkeypatch.delenv(key, raising=False)


@pytest.fixture(autouse=True)
def fake_database(monkeypatch):
    """Tests keep certificate IDs in a dictionary instead of MySQL."""
    from app.db import database

    saved = {}
    monkeypatch.setattr(database, "save_certificates", lambda pairs: saved.update(pairs))
    monkeypatch.setattr(database, "save_email", lambda *row: None)
    monkeypatch.setattr(database, "find_certificate", lambda certificate_id: (
        (saved[certificate_id], "2026-12-14") if certificate_id in saved else None
    ))
    return saved
