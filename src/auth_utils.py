"""Authentication: passwords, sessions, throttling and Google sign-in.

Sessions
    A signed-in user is held in st.session_state["user"], which lives as long as the
    browser tab's Streamlit session. With ENABLE_PERSISTENT_LOGIN=1 a remember-me cookie
    also restores it after a reload. That cookie is a random token whose SHA-256 is a
    row in user_sessions: signing out deletes the row, so a copied cookie stops working
    at once. Every user has a session_version, raised on password change, password
    reset and account deletion; revalidate_session_user() runs on every script run and
    signs out any session or cookie issued under an older version.

    The cookie is written from JavaScript, because Streamlit gives a script no way to set
    response headers, so it cannot be HttpOnly. SameSite=Strict, Secure on HTTPS and the
    server-side record protect it instead. The load balancer's Content-Security-Policy
    (deploy/haproxy.cfg) has to allow inline scripts for Streamlit, so it would not stop
    an injected script from reading the cookie (docs/KNOWN_ISSUES.md §13).

Throttling
    Counters live in the database (src/rate_limit.py), so every app process behind the
    load balancer shares them, and they are keyed on the client address from
    src/client_identity.py, which a client cannot choose. Sign-in has a hard limit per
    client and per account-and-client pair. There is deliberately no hard lock per
    account alone: anyone who knows an address could use it to lock the owner out
    (docs/KNOWN_ISSUES.md §1). Failures against one account from many clients only slow
    each attempt down.
"""

import base64
import hashlib
import json
import logging
import os
import secrets
import time
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie
from typing import Optional
from urllib.parse import unquote

import bcrypt
import streamlit as st
import streamlit.components.v1 as components

from src import config as _app_config  # Also ensures .env is loaded.
from src import rate_limit
from src.client_identity import client_ip
from src.database import PasswordResetToken, User, UserSession, get_db
from src.oauth_utils import build_google_auth_url, create_oauth_state_token, new_oauth_nonce

_logger = logging.getLogger(__name__)

_SESSION_SECONDS = 3 * 24 * 3600  # 3 days
_COOKIE_NAME = "excelcv_session"
GOOGLE_ONLY_PASSWORD = "GOOGLE_OAUTH"


_LOGIN_WINDOW_SECONDS = _app_config.env_int("AUTH_LOGIN_WINDOW_SECONDS", 900, 60)
# Failures for one account from one client before that pair is refused for the window.
_LOGIN_MAX_ATTEMPTS = _app_config.env_int("AUTH_LOGIN_MAX_ATTEMPTS", 5, 1)
# Failures from one client across all accounts (credential stuffing).
_LOGIN_CLIENT_MAX_ATTEMPTS = _app_config.env_int("AUTH_LOGIN_CLIENT_MAX_ATTEMPTS", 30, 1)
# Failures for one account from all clients before each further attempt is slowed down.
_LOGIN_ACCOUNT_SLOWDOWN_AFTER = _app_config.env_int("AUTH_LOGIN_ACCOUNT_SLOWDOWN_AFTER", 20, 1)
_LOGIN_SLOWDOWN_SECONDS = 2.0
_RESET_WINDOW_SECONDS = _app_config.env_int("AUTH_RESET_WINDOW_SECONDS", 1800, 60)
_RESET_MAX_ATTEMPTS = _app_config.env_int("AUTH_RESET_MAX_ATTEMPTS", 3, 1)
_RESET_CLIENT_MAX_ATTEMPTS = _app_config.env_int("AUTH_RESET_CLIENT_MAX_ATTEMPTS", 10, 1)
# Reset emails to one address from all clients: stops anyone flooding an inbox. Higher
# than the per-client limit so a single attacker cannot use it to block the owner.
_RESET_ACCOUNT_MAX_EMAILS = _app_config.env_int("AUTH_RESET_ACCOUNT_MAX_EMAILS", 10, 1)
_SIGNUP_WINDOW_SECONDS = 3600
_SIGNUP_MAX_PER_CLIENT = _app_config.env_int("AUTH_SIGNUP_MAX_PER_HOUR", 5, 1)

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128


def _normalized_email(email: str) -> str:
    return (email or "").strip().lower()


def email_rate_limit_keys(email: str) -> tuple[list[str], list[str]]:
    """The rate-limit keys that name *email*: whole keys, and prefixes of keys that add a
    client address. Deleting an account deletes these too (the privacy policy says so)."""
    e = _normalized_email(email)
    return (
        [f"login:email:{e}", f"reset:email:{e}"],
        [f"login:email+client:{e}|", f"reset:email+client:{e}|"],
    )


def _client_fingerprint() -> str:
    """The client address used as the throttling key (see src/client_identity.py)."""
    return client_ip()


def _login_limits(email: str) -> list[tuple[str, rate_limit.Limit]]:
    email_key = _normalized_email(email)
    client_key = _client_fingerprint()
    limits = [
        (
            f"login:client:{client_key}",
            rate_limit.Limit(_LOGIN_CLIENT_MAX_ATTEMPTS, _LOGIN_WINDOW_SECONDS),
        ),
    ]
    if email_key:
        limits.append(
            (
                f"login:email+client:{email_key}|{client_key}",
                rate_limit.Limit(_LOGIN_MAX_ATTEMPTS, _LOGIN_WINDOW_SECONDS),
            )
        )
    return limits


def _login_account_key(email: str) -> str:
    return f"login:email:{_normalized_email(email)}"


def _login_account_limit() -> rate_limit.Limit:
    return rate_limit.Limit(_LOGIN_ACCOUNT_SLOWDOWN_AFTER, _LOGIN_WINDOW_SECONDS)


def _reset_limits(email: str) -> list[tuple[str, rate_limit.Limit]]:
    email_key = _normalized_email(email)
    client_key = _client_fingerprint()
    limits = [
        (
            f"reset:client:{client_key}",
            rate_limit.Limit(_RESET_CLIENT_MAX_ATTEMPTS, _RESET_WINDOW_SECONDS),
        ),
    ]
    if email_key:
        limits.append(
            (
                f"reset:email+client:{email_key}|{client_key}",
                rate_limit.Limit(_RESET_MAX_ATTEMPTS, _RESET_WINDOW_SECONDS),
            )
        )
        limits.append(
            (
                f"reset:email:{email_key}",
                rate_limit.Limit(_RESET_ACCOUNT_MAX_EMAILS, _RESET_WINDOW_SECONDS),
            )
        )
    return limits


def _peek_all(limits: list[tuple[str, rate_limit.Limit]]) -> tuple[bool, int]:
    retry_after = 0
    for key, limit in limits:
        decision = rate_limit.peek(key, limit)
        if not decision.allowed:
            retry_after = max(retry_after, decision.retry_after)
    return retry_after <= 0, retry_after


def check_login_throttle(email: str) -> tuple[bool, int]:
    """Return (allowed, retry_after_seconds) for a sign-in attempt.

    When the account has had many failures from many clients the attempt is still
    allowed, after a short delay, so the owner is never locked out by someone else.
    """
    allowed, retry_after = _peek_all(_login_limits(email))
    if allowed and _normalized_email(email):
        if not rate_limit.peek(_login_account_key(email), _login_account_limit()).allowed:
            time.sleep(_LOGIN_SLOWDOWN_SECONDS)
    return allowed, retry_after


def record_login_failure(email: str) -> None:
    """Count a failed sign-in against the client, the account-and-client pair and the account."""
    for key, limit in _login_limits(email):
        rate_limit.hit(key, limit)
    if _normalized_email(email):
        rate_limit.hit(_login_account_key(email), _login_account_limit())


def clear_login_failures(email: str) -> None:
    """Forget this account-and-client pair's failures after a successful sign-in.

    The per-client counter is kept on purpose: otherwise an attacker could clear it by
    signing in to an account of their own between guesses at other accounts.
    """
    email_key = _normalized_email(email)
    if email_key:
        rate_limit.reset(f"login:email+client:{email_key}|{_client_fingerprint()}")


def check_password_reset_throttle(email: str) -> tuple[bool, int]:
    """Return (allowed, retry_after_seconds) for forgot-password requests."""
    return _peek_all(_reset_limits(email))


def record_password_reset_attempt(email: str) -> None:
    """Record a forgot-password request attempt for throttling."""
    for key, limit in _reset_limits(email):
        rate_limit.hit(key, limit)


def check_signup_allowed() -> tuple[bool, int]:
    """Count a sign-up attempt from this client; return (allowed, retry_after_seconds)."""
    decision = rate_limit.hit(
        f"signup:client:{_client_fingerprint()}",
        rate_limit.Limit(_SIGNUP_MAX_PER_CLIENT, _SIGNUP_WINDOW_SECONDS),
    )
    return decision.allowed, decision.retry_after


def _session_secret() -> str:
    return (os.environ.get("SESSION_SECRET") or "").strip()


def _persistent_login_enabled() -> bool:
    return str(os.environ.get("ENABLE_PERSISTENT_LOGIN", "0")).strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _ensure_session_secret() -> str:
    """Return configured session secret or raise a clear startup/runtime error.

    Rejects a missing value, known published placeholders and anything too short.
    """
    return _app_config.require_strong_secret(_session_secret(), "SESSION_SECRET")


def assert_session_secret_configured() -> None:
    """Public startup guard for auth configuration."""
    _ensure_session_secret()


def _is_request_secure() -> bool:
    """Best-effort detection of HTTPS requests behind direct/proxy deployments."""
    try:
        proto = str(st.context.headers.get("X-Forwarded-Proto", "")).lower()
        if proto:
            return proto == "https"
        proto = str(st.context.headers.get("X-Forwarded-Protocol", "")).lower()
        if proto:
            return proto == "https"
        url = str(getattr(st.context, "url", "") or "").lower()
        if url.startswith("https://"):
            return True
    except Exception:
        return False
    return False


def build_session_cookie_header(token: str, max_age: int = _SESSION_SECONDS) -> str:
    """Build hardened session-cookie attributes for JS cookie writes."""
    parts = [
        f"{_COOKIE_NAME}={token}",
        f"max-age={int(max_age)}",
        "path=/",
        "SameSite=Strict",
    ]
    if _is_request_secure():
        parts.append("Secure")
    return "; ".join(parts)


def _write_browser_cookie(cookie: str) -> None:
    """Write a cookie string from both the component iframe and the parent window."""
    components.html(
        f"""<script>
(function() {{
  var cookie = {json.dumps(cookie)};
  try {{ document.cookie = cookie; }} catch(e) {{}}
  try {{
    var w = window.parent && window.parent !== window ? window.parent : window;
    w.document.cookie = cookie;
  }} catch(e) {{}}
}})();
</script>""",
        height=0,
    )


def _read_request_cookie(name: str) -> str:
    """Return a cookie value from the current request, or "" if absent."""
    token = ""

    # Primary path: Streamlit exposes parsed cookies here on current runtimes.
    try:
        context_cookies = getattr(st.context, "cookies", None)
        if context_cookies:
            token = str(context_cookies.get(name, "")).strip()
    except Exception:
        token = ""

    # Fallback path: parse raw Cookie header if context cookies are unavailable.
    if not token:
        headers = st.context.headers
        cookie_header = headers.get("Cookie") or headers.get("cookie") or ""
        if not cookie_header:
            for key, value in dict(headers).items():
                if str(key).lower() == "cookie":
                    cookie_header = str(value)
                    break
        if cookie_header:
            parsed = SimpleCookie()
            parsed.load(cookie_header)
            morsel = parsed.get(name)
            if morsel:
                token = morsel.value.strip()

    # Some environments encode cookie values; normalize before validation.
    return unquote(token)


# ── OAuth browser binding ─────────────────────────────────────────────────────
#
# The Google button is a full-page navigation, so the callback arrives in a NEW
# Streamlit session whose st.session_state is empty. The nonce therefore travels in
# a browser cookie. SameSite=Lax is the usual setting for OAuth state cookies, so the
# cross-site return from Google cannot drop it. No max-age: the signed state expires.
#
# Known race, accepted: the cookie is written by a components.html script, which runs
# after its iframe loads and has no ordering guarantee against the link becoming
# clickable. A click inside that window reaches the callback with no cookie and fails
# closed; app.py then tells the user to click Continue with Google again. Making the
# link inert until the script runs was rejected: it would tie the login button to
# Streamlit DOM and iframe-sandbox details and break theming.

_OAUTH_NONCE_COOKIE = "excelcv_oauth_nonce"
_OAUTH_NONCE_SESSION_KEY = "oauth_nonce"


def _oauth_nonce_cookie_header(nonce: str, *, expire: bool = False) -> str:
    parts = [f"{_OAUTH_NONCE_COOKIE}={nonce}", "path=/", "SameSite=Lax"]
    if expire:
        parts.append("max-age=0")
    if _is_request_secure():
        parts.append("Secure")
    return "; ".join(parts)


def begin_google_oauth(next_page: Optional[str] = None) -> str:
    """Return a Google sign-in URL whose state only this browser can redeem.

    Keeps one nonce per Streamlit session so reruns of the auth page reuse it, and
    stores it in a browser cookie that the callback session reads back.
    """
    nonce = str(st.session_state.get(_OAUTH_NONCE_SESSION_KEY) or "")
    if not nonce:
        nonce = new_oauth_nonce()
        st.session_state[_OAUTH_NONCE_SESSION_KEY] = nonce
    _write_browser_cookie(_oauth_nonce_cookie_header(nonce))
    state = create_oauth_state_token(next_page=next_page, nonce=nonce)
    return build_google_auth_url(state=state)


def take_oauth_nonce() -> str:
    """Return this browser's OAuth nonce for the callback and clear it so it is used once."""
    try:
        nonce = _read_request_cookie(_OAUTH_NONCE_COOKIE)
    except Exception:
        nonce = ""
    st.session_state.pop(_OAUTH_NONCE_SESSION_KEY, None)
    if nonce:
        _write_browser_cookie(_oauth_nonce_cookie_header("", expire=True))
    return nonce


# ── Server-side sessions ─────────────────────────────────────────────────────


def _token_hash(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _user_dict(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "session_version": int(user.session_version or 0),
    }


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def create_session_token(user_dict: dict) -> str:
    """Record a new remember-me session for *user_dict* and return its raw token."""
    raw = secrets.token_urlsafe(32)
    db = get_db()
    try:
        db.add(
            UserSession(
                token_hash=_token_hash(raw),
                user_id=str(user_dict["id"]),
                session_version=int(user_dict.get("session_version", 0) or 0),
                expires_at=datetime.now(timezone.utc) + timedelta(seconds=_SESSION_SECONDS),
            )
        )
        db.commit()
    finally:
        db.close()
    return raw


def validate_session_token(token: str) -> Optional[dict]:
    """Return the user dict for a live remember-me token, else None.

    Live means: the row exists and has not expired, the user still exists, and the
    user's session_version is the one the session was issued under.
    """
    if not token or len(token) > 256:
        return None
    db = get_db()
    try:
        record = db.get(UserSession, _token_hash(token))
        if record is None:
            return None
        if _as_utc(record.expires_at) < datetime.now(timezone.utc):
            db.delete(record)
            db.commit()
            return None
        user = db.get(User, record.user_id)
        if user is None or int(user.session_version or 0) != record.session_version:
            db.delete(record)
            db.commit()
            return None
        return _user_dict(user)
    except Exception:
        db.rollback()
        _logger.exception("Could not validate a session token")
        return None
    finally:
        db.close()


def revoke_session_token(token: str) -> None:
    """Delete the remember-me session behind *token*, if there is one."""
    if not token:
        return
    db = get_db()
    try:
        db.query(UserSession).filter(UserSession.token_hash == _token_hash(token)).delete()
        db.commit()
    except Exception:
        db.rollback()
        _logger.exception("Could not revoke a session token")
    finally:
        db.close()


def revoke_session_cookie() -> None:
    """Revoke the remember-me session named by this request's cookie."""
    try:
        token = _read_request_cookie(_COOKIE_NAME)
    except Exception:
        token = ""
    revoke_session_token(token)


def restore_session_from_cookie() -> bool:
    """Read the session cookie from request headers and restore login if valid.

    Must be called once at the top of main() before any auth checks.
    Returns True if a session was restored.
    """
    if st.session_state.get("user"):
        return True
    if not _persistent_login_enabled():
        return False
    try:
        token = _read_request_cookie(_COOKIE_NAME)
        if not token:
            return False
        user = validate_session_token(token)
        if user:
            st.session_state["user"] = user
            return True
    except Exception:
        _logger.exception("Could not restore a session from its cookie")
    return False


def revalidate_session_user() -> bool:
    """Sign this session out if its user was deleted or its session_version moved on.

    Runs on every script run, so a password change, a password reset or an account
    deletion elsewhere ends this session at its next interaction. Returns True when the
    session was signed out.
    """
    user = st.session_state.get("user")
    if not isinstance(user, dict) or not user.get("id"):
        return False
    db = get_db()
    try:
        current = db.get(User, str(user["id"]))
        still_valid = current is not None and int(current.session_version or 0) == int(
            user.get("session_version", 0) or 0
        )
    except Exception:
        _logger.exception("Could not revalidate the signed-in user")
        return False  # A database hiccup must not sign everyone out.
    finally:
        db.close()
    if still_valid:
        return False
    logout_user()
    return True


def bump_session_version(db, user: User) -> int:
    """Invalidate every existing session of *user*; the caller commits."""
    user.session_version = int(user.session_version or 0) + 1
    db.query(UserSession).filter(UserSession.user_id == user.id).delete()
    return user.session_version


# ── Passwords and accounts ────────────────────────────────────────────────────


# bcrypt reads at most 72 bytes, so hashing the password directly made two passwords that
# share their first 72 bytes interchangeable. Hashes now go through SHA-256 first (the
# bcrypt_sha256 scheme): the base64 digest is 44 bytes with no NUL, so every character
# counts. The prefix tells these hashes from the older ones.
_HASH_PREFIX = "bcrypt-sha256$"


def _prehash(password: str) -> bytes:
    return base64.b64encode(hashlib.sha256(password.encode("utf-8")).digest())


def _legacy_bytes(password: str) -> bytes:
    """What hashes made before the prefix were computed from: the first 72 bytes."""
    return password.encode("utf-8")[:72]


def hash_password(password: str) -> str:
    hashed = bcrypt.hashpw(_prehash(password), bcrypt.gensalt(rounds=12))
    return _HASH_PREFIX + hashed.decode("utf-8")


def password_needs_rehash(hashed: str) -> bool:
    """True for a password hash in the old, truncating format."""
    return hashed != GOOGLE_ONLY_PASSWORD and not hashed.startswith(_HASH_PREFIX)


# A real bcrypt hash of a random value, checked when an email is unknown so that a
# failed sign-in takes the same time whether or not the account exists.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def verify_password(plain: str, hashed: str) -> bool:
    try:
        if hashed.startswith(_HASH_PREFIX):
            stored = hashed[len(_HASH_PREFIX) :].encode("utf-8")
            return bcrypt.checkpw(_prehash(plain), stored)
        return bcrypt.checkpw(_legacy_bytes(plain), hashed.encode("utf-8"))
    except ValueError:  # a malformed stored hash
        _logger.warning("A stored password hash is malformed")
        return False


MAX_EMAIL_LENGTH = 254
INVALID_EMAIL_MESSAGE = "Enter a valid email address (e.g. you@example.com)."


def email_problem(email: str) -> Optional[str]:
    """Return why *email* is not acceptable, or None.

    A light shape check (something@domain.tld, no spaces); sign-up does not verify that
    the address receives mail.
    """
    cleaned = _normalized_email(email)
    local, _, domain = cleaned.partition("@")
    if not local or "." not in domain or any(ch.isspace() for ch in cleaned):
        return INVALID_EMAIL_MESSAGE
    if domain.startswith(".") or domain.endswith(".") or "@" in domain:
        return INVALID_EMAIL_MESSAGE
    if len(cleaned) > MAX_EMAIL_LENGTH:
        return f"Email must be at most {MAX_EMAIL_LENGTH} characters."
    return None


def password_problem(password: str) -> Optional[str]:
    """Return why *password* is not acceptable, or None."""
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
    if len(password) > MAX_PASSWORD_LENGTH:
        return f"Password must be at most {MAX_PASSWORD_LENGTH} characters."
    return None


def create_user(full_name: str, email: str, password: str) -> tuple[Optional[dict], Optional[str]]:
    """Register a new user. Returns (user_dict, None) or (None, error_message)."""
    problem = email_problem(email) or password_problem(password)
    if problem:
        return None, problem
    allowed, retry_after = check_signup_allowed()
    if not allowed:
        minutes = max(1, retry_after // 60)
        return None, f"Too many accounts created from this network. Try again in {minutes} min."
    db = get_db()
    try:
        if db.query(User).filter(User.email == _normalized_email(email)).first():
            return None, "Email is already registered."
        user = User(
            full_name=full_name.strip()[:255],
            email=_normalized_email(email),
            hashed_password=hash_password(password),
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return _user_dict(user), None
    finally:
        db.close()


def authenticate_user(email: str, password: str) -> Optional[dict]:
    """Verify credentials. Returns user dict on success, None on failure."""
    db = get_db()
    try:
        user = db.query(User).filter(User.email == _normalized_email(email)).first()
        if not user or user.hashed_password == GOOGLE_ONLY_PASSWORD:
            verify_password(password, _DUMMY_HASH)
            return None
        if not verify_password(password, user.hashed_password):
            return None
        if password_needs_rehash(user.hashed_password):
            # Upgrade an old, truncating hash now that the password is known.
            user.hashed_password = hash_password(password)
            db.commit()
        return _user_dict(user)
    finally:
        db.close()


def get_session_user() -> Optional[dict]:
    return st.session_state.get("user")


def login_user(user_dict: dict) -> None:
    st.session_state["user"] = user_dict


_SESSION_COOKIE_STATE_KEY = "_session_cookie_header"


def set_session_cookie(user_dict: dict) -> None:
    """Create a remember-me token and queue its cookie for write_session_cookie().

    Not written here: callers sign in and then st.rerun() at once, and a component
    rendered in a run that reruns may never reach the browser, so the cookie was
    sometimes lost and the next reload signed the user out.
    """
    if not _persistent_login_enabled():
        return
    token = create_session_token(user_dict)
    st.session_state[_SESSION_COOKIE_STATE_KEY] = build_session_cookie_header(
        token, _SESSION_SECONDS
    )


def write_session_cookie() -> None:
    """Write the signed-in user's remember-me cookie; app.py calls this at the end of
    every run that completes. The content only changes when the token does, so
    Streamlit keeps the same element and the script is not run again on every rerun."""
    cookie = st.session_state.get(_SESSION_COOKIE_STATE_KEY)
    if cookie and st.session_state.get("user"):
        _write_browser_cookie(cookie)


def logout_user() -> None:
    """Clear the signed-in user and every piece of per-user state from this session.

    The caller revokes the remember-me cookie separately (revoke_session_cookie()),
    because that needs the request's cookie, which an account deletion does not.
    """
    for key in [
        "user",
        _SESSION_COOKIE_STATE_KEY,
        "cv_builder_data",
        "analysis",
        "cv_text",
        "job_description",
        "jd",
        "cv_name",
        "cv_file_size",
        "issues",
        "report_snapshot_id",
        "comparison_results",
        "comparison_errors",
        "comparison_warnings",
        "comparison_signature",
        "comparison_attempted",
        "compare_upload_warnings",
        "compare_upload_hydration_retries",
        "compare_jd",
        "compare_selected_files",
        "compare_cvs_rev",
        "guest_session_id",
    ]:
        st.session_state.pop(key, None)

    for state_key in list(st.session_state.keys()):
        if str(state_key).startswith("compare_cvs_input_"):
            st.session_state.pop(state_key, None)

    # Remove all resume-builder keys in one pass (covers old/new naming variants).
    for state_key in list(st.session_state.keys()):
        if str(state_key).startswith("cvb_"):
            st.session_state.pop(state_key, None)

    # Legacy key kept for backwards compatibility with older sessions.
    st.session_state.pop("cvb_skill_ids", None)
    st.session_state["page"] = "home"


# ── Google OAuth ──────────────────────────────────────────────────────────────

GOOGLE_LINK_REFUSED = (
    "An account with this email already exists. Sign in with your password, or use "
    "Forgot password if you don't have it."
)


def get_or_create_google_user(google_info: dict) -> tuple[Optional[dict], Optional[str]]:
    """Find or create the user for a Google sign-in. Returns (user_dict, error).

    - A Google ID that is already linked signs in to its account.
    - A verified email with no account creates a Google-only account.
    - A verified email that belongs to a password account is refused, not linked.
      Sign-up does not verify email ownership, so linking would hand the account, and
      the victim's resumes, to whoever registered the address first with a password
      they know (account pre-hijacking). The owner can still sign in with the password,
      or reset it by email, which ends any sessions the squatter had.
    - An unverified Google email is refused.
    """
    google_id = str(google_info.get("sub", "") or "").strip()
    email = _normalized_email(str(google_info.get("email", "") or ""))
    name = str(google_info.get("name", "") or "") or email.split("@")[0]
    email_verified = google_info.get("email_verified") is True
    if not google_id or not email:
        return None, "Google did not return an account identity. Please try again."

    db = get_db()
    try:
        user = db.query(User).filter(User.google_id == google_id).first()
        if user:
            return _user_dict(user), None
        if not email_verified:
            return None, "Your Google account's email address is not verified."
        if db.query(User).filter(User.email == email).first():
            return None, GOOGLE_LINK_REFUSED
        user = User(
            full_name=name[:255],
            email=email,
            hashed_password=GOOGLE_ONLY_PASSWORD,
            google_id=google_id,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return _user_dict(user), None
    except Exception:
        db.rollback()
        _logger.exception("Google sign-in could not find or create a user")
        return None, "Could not complete Google sign-in. Please try again."
    finally:
        db.close()


# ── Password Reset ────────────────────────────────────────────────────────────


def create_password_reset_token(email: str) -> Optional[str]:
    """Generate a password-reset token for *email* and persist its hash.

    Returns the raw (unhashed) token to be e-mailed to the user.
    Returns None if the email is not registered (do not reveal this to the UI).
    """
    db = get_db()
    try:
        user = db.query(User).filter(User.email == _normalized_email(email)).first()
        if not user:
            return None
        db.query(PasswordResetToken).filter(PasswordResetToken.user_id == user.id).delete()
        raw = secrets.token_urlsafe(32)
        expires_at = datetime.now(timezone.utc) + timedelta(hours=1)
        db.add(
            PasswordResetToken(user_id=user.id, token_hash=_token_hash(raw), expires_at=expires_at)
        )
        db.commit()
        return raw
    except Exception:
        db.rollback()
        _logger.exception("Could not create a password reset token")
        return None
    finally:
        db.close()


def use_password_reset_token(raw_token: str, new_password: str) -> tuple[bool, str]:
    """Verify token, update password, and invalidate the token and every session.

    Returns (True, "") on success or (False, error_message) on failure.
    """
    problem = password_problem(new_password)
    if problem:
        return False, problem

    db = get_db()
    try:
        record = (
            db.query(PasswordResetToken)
            .filter(PasswordResetToken.token_hash == _token_hash(raw_token))
            .first()
        )
        if not record:
            return False, "Invalid or expired reset link. Please request a new one."
        if _as_utc(record.expires_at) < datetime.now(timezone.utc):
            db.delete(record)
            db.commit()
            return False, "This reset link has expired. Please request a new one."
        user = db.query(User).filter(User.id == record.user_id).first()
        if not user:
            return False, "Account not found."
        user.hashed_password = hash_password(new_password)
        bump_session_version(db, user)
        db.delete(record)
        db.commit()
        return True, ""
    except Exception:
        db.rollback()
        _logger.exception("Password reset failed")
        return False, "An error occurred. Please try again."
    finally:
        db.close()
