from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_vercel_dependencies_match_backend():
    """The Vercel builder needs a standalone manifest next to api/index.py."""
    local = (ROOT / "backend/requirements.txt").read_text(encoding="utf8")
    deployed = (ROOT / "api/requirements.txt").read_text(encoding="utf8")
    assert deployed == local, "Copy backend/requirements.txt to api/requirements.txt before deployment."
