import pytest


@pytest.fixture(autouse=True)
def offline_by_default(monkeypatch):
    # Never spend a developer's live quota in the regression suite.
    monkeypatch.setenv("GROQ_API_KEY", "")
