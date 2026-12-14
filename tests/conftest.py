import pytest


@pytest.fixture(autouse=True)
def no_real_ai(monkeypatch):
    """Tests never call Gemini or Groq unless a test puts in a fake."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
