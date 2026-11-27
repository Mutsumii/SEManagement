"""Local project configuration loading."""

from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[3]


def load_project_env(path: Path | None = None) -> bool:
    """Load the repository-root .env without overriding process environment values."""
    env_path = path or ROOT / ".env"
    if not env_path.is_file():
        return False
    return load_dotenv(env_path, override=False)
