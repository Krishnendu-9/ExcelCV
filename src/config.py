"""Application configuration and environment helpers."""

import os
from typing import Optional

from dotenv import load_dotenv

# Load env from .env only. `override=False` keeps real environment variables as the
# source of truth. .env.example is documentation, never a config source: its values are
# public placeholders, and every optional setting already has a default in code.
load_dotenv(".env", override=False)

MAX_FILE_MB = 2
MAX_FILE_BYTES = MAX_FILE_MB * 1024 * 1024


def env_int(name: str, default: int, minimum: int, maximum: Optional[int] = None) -> int:
    """Integer setting *name*, or *default* when unset or not a number, kept in range."""
    try:
        value = int(str(os.environ.get(name, str(default))).strip() or str(default))
    except ValueError:
        value = default
    value = max(minimum, value)
    return min(value, maximum) if maximum is not None else value


SESSION_SECRET_MIN_LENGTH = 32
SESSION_SECRET_GENERATOR = 'python -c "import secrets; print(secrets.token_hex(32))"'

# Published placeholder values, compared after lowercasing and dropping separators.
_PLACEHOLDER_SECRETS = {
    "changethistoarandomsecret",  # the exact value shipped in .env.example
    "changeme",
    "changethis",
    "changeit",
    "secret",
    "sessionsecret",
    "yoursessionsecret",
    "yoursecret",
    "yoursecretkey",
    "replaceme",
}
# Fragments that mark a value as a placeholder wherever they appear in it.
_PLACEHOLDER_FRAGMENTS = ("changethis", "changeme", "replaceme", "yoursecret")


def require_strong_secret(value: Optional[str], name: str = "SESSION_SECRET") -> str:
    """Return *value* stripped, or raise RuntimeError if it is missing, a placeholder or short."""
    secret = (value or "").strip()
    fix = (
        f"Generate one with: {SESSION_SECRET_GENERATOR} and set {name} in your environment or .env."
    )
    if not secret:
        raise RuntimeError(f"{name} is required for secure authentication. {fix}")
    folded = "".join(ch for ch in secret.lower() if ch.isalnum())
    if folded in _PLACEHOLDER_SECRETS or any(frag in folded for frag in _PLACEHOLDER_FRAGMENTS):
        raise RuntimeError(f"{name} is set to a published placeholder value. {fix}")
    if len(secret) < SESSION_SECRET_MIN_LENGTH:
        raise RuntimeError(
            f"{name} must be at least {SESSION_SECRET_MIN_LENGTH} characters "
            f"(got {len(secret)}). {fix}"
        )
    return secret


DEFAULT_SUPPORT_EMAIL = "excelcv.support@gmail.com"


def support_email() -> str:
    """The support inbox (SUPPORT_EMAIL): shown to users for support and privacy requests,
    and where contact and feedback messages are delivered."""
    return (os.environ.get("SUPPORT_EMAIL") or "").strip() or DEFAULT_SUPPORT_EMAIL


def app_url() -> str:
    """The address users open the app at (APP_URL), used for links in emails.

    Falls back to GOOGLE_REDIRECT_URI, which is the same address when Google sign-in is
    set up, and then to the local Streamlit address.
    """
    url = (os.environ.get("APP_URL") or "").strip()
    url = url or (os.environ.get("GOOGLE_REDIRECT_URI") or "").strip()
    return (url or "http://localhost:8501").rstrip("/")


def get_api_key() -> Optional[str]:
    """Return Gemini API key from environment, if available."""
    return os.getenv("GOOGLE_API_KEY")
