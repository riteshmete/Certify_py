import pytest


@pytest.fixture(autouse=True)
def no_real_ai(monkeypatch):
    """Tests never call Gemini or Groq unless a test puts in a fake."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)


@pytest.fixture(autouse=True)
def fake_database(monkeypatch):
    """Tests keep certificate IDs in a dictionary instead of MySQL."""
    from app import database

    saved = {}
    monkeypatch.setattr(database, "save_certificates", lambda pairs: saved.update(pairs))
    monkeypatch.setattr(database, "find_certificate", lambda certificate_id: (
        (saved[certificate_id], "2026-12-14") if certificate_id in saved else None
    ))
    return saved
