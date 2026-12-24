"""Account changes made from the Settings page: email, password, Google link, deletion.

Each function returns (ok, message), where the message is safe to show the user.
Unexpected failures are logged and rolled back, and give a generic message.
"""

from __future__ import annotations

import logging

from sqlalchemy import or_

from src.auth_utils import (
    GOOGLE_ONLY_PASSWORD,
    bump_session_version,
    email_problem,
    email_rate_limit_keys,
    hash_password,
    password_problem,
    verify_password,
)
from src.database import (
    CV,
    Analysis,
    Comparison,
    PasswordResetToken,
    RateLimitCounter,
    User,
    UserSession,
    get_db,
)

_logger = logging.getLogger(__name__)


def load_user(user_id: str) -> User | None:
    db = get_db()
    try:
        return db.query(User).filter(User.id == user_id).first()
    finally:
        db.close()


def change_email(user_id: str, current_password: str, new_email: str) -> tuple[bool, str]:
    db = get_db()
    try:
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            return False, "User not found."
        if user.hashed_password == GOOGLE_ONLY_PASSWORD:
            return False, "Google-only accounts cannot change email here."
        if not verify_password(current_password, user.hashed_password):
            return False, "Current password is incorrect."
        problem = email_problem(new_email)
        if problem:
            return False, problem
        cleaned = new_email.lower().strip()
        if db.query(User).filter(User.email == cleaned).first():
            return False, "This email is already in use."
        user.email = cleaned
        db.commit()
        return True, "Email updated successfully."
    except Exception:
        db.rollback()
        _logger.exception("Email change failed")
        return False, "Could not update email. Please try again."
    finally:
        db.close()


def change_password(
    user_id: str, current_password: str, new_password: str
) -> tuple[bool, str, int | None]:
    """Change the password and sign out every session of this account.

    Returns (ok, message, new_session_version). The caller moves the current session
    to the new version so that it alone stays signed in.
    """
    db = get_db()
    try:
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            return False, "User not found.", None
        if user.hashed_password == GOOGLE_ONLY_PASSWORD:
            return False, "Google-only accounts cannot change password here.", None
        if not verify_password(current_password, user.hashed_password):
            return False, "Current password is incorrect.", None
        problem = password_problem(new_password)
        if problem:
            return False, problem, None
        user.hashed_password = hash_password(new_password)
        new_version = bump_session_version(db, user)
        db.commit()
        return True, "Password updated. Other devices have been signed out.", new_version
    except Exception:
        db.rollback()
        _logger.exception("Password change failed")
        return False, "Could not update password. Please try again.", None
    finally:
        db.close()


def disconnect_google(user_id: str) -> tuple[bool, str]:
    """Unlink the Google identity. Refuses if it would lock the user out (no password set)."""
    db = get_db()
    try:
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            return False, "User not found."
        if user.hashed_password == GOOGLE_ONLY_PASSWORD:
            return False, "Set a password first — disconnecting Google would lock you out."
        if not user.google_id:
            return False, "Google account is not connected."
        user.google_id = None
        db.commit()
        return True, "Google account disconnected."
    except Exception:
        db.rollback()
        _logger.exception("Google disconnect failed")
        return False, "Could not disconnect Google. Please try again."
    finally:
        db.close()


def delete_account(user_id: str) -> tuple[bool, str]:
    """Delete the user and everything stored about them, in one transaction."""
    db = get_db()
    try:
        db.query(PasswordResetToken).filter(PasswordResetToken.user_id == user_id).delete()
        db.query(UserSession).filter(UserSession.user_id == user_id).delete()
        db.query(Analysis).filter(Analysis.user_id == user_id).delete()
        db.query(CV).filter(CV.user_id == user_id).delete()
        db.query(Comparison).filter(Comparison.user_id == user_id).delete()
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            return False, "User not found."
        # Throttling counters keyed on the address expire within the hour anyway, but
        # they name the person, so they go with the account.
        whole, prefixes = email_rate_limit_keys(user.email)
        db.query(RateLimitCounter).filter(
            or_(
                RateLimitCounter.key.in_(whole),
                *(RateLimitCounter.key.startswith(p, autoescape=True) for p in prefixes),
            )
        ).delete(synchronize_session=False)
        db.delete(user)
        db.commit()
        return True, "Account deleted."
    except Exception:
        db.rollback()
        _logger.exception("Account deletion failed")
        return False, "Could not delete account. Please try again."
    finally:
        db.close()
