"""Passwords, revocable sessions, and sign-in / reset / sign-up throttling."""

import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from src import auth_utils, database
from src.database import User, UserSession
from tests.temp_db import TempDatabaseTestCase


class PasswordTests(unittest.TestCase):
    def test_hash_and_verify_password(self) -> None:
        hashed = auth_utils.hash_password("StrongPass123!")
        self.assertTrue(auth_utils.verify_password("StrongPass123!", hashed))
        self.assertFalse(auth_utils.verify_password("WrongPass123!", hashed))

    def test_verify_password_invalid_hash_returns_false(self) -> None:
        self.assertFalse(auth_utils.verify_password("anything", "not-a-valid-bcrypt-hash"))

    def test_password_rules(self) -> None:
        self.assertIsNotNone(auth_utils.password_problem("short"))
        self.assertIsNotNone(auth_utils.password_problem("x" * 129))
        self.assertIsNone(auth_utils.password_problem("long enough"))

    def test_every_character_counts_past_bcrypts_72_bytes(self) -> None:
        # bcrypt alone reads 72 bytes, so these two used to hash the same.
        base = "x" * 72
        hashed = auth_utils.hash_password(base + "-first")
        self.assertTrue(hashed.startswith("bcrypt-sha256$"))
        self.assertTrue(auth_utils.verify_password(base + "-first", hashed))
        self.assertFalse(auth_utils.verify_password(base + "-other", hashed))
        self.assertFalse(auth_utils.verify_password(base, hashed))

    def test_multibyte_passwords_at_the_length_limit(self) -> None:
        password = "é" * 128  # 256 bytes in UTF-8
        hashed = auth_utils.hash_password(password)
        self.assertTrue(auth_utils.verify_password(password, hashed))
        self.assertFalse(auth_utils.verify_password("é" * 127 + "e", hashed))

    def test_old_truncating_hashes_still_verify(self) -> None:
        import bcrypt

        legacy = bcrypt.hashpw(b"CorrectHorse1", bcrypt.gensalt(rounds=4)).decode()
        self.assertTrue(auth_utils.password_needs_rehash(legacy))
        self.assertTrue(auth_utils.verify_password("CorrectHorse1", legacy))
        self.assertFalse(auth_utils.verify_password("wrong-password", legacy))
        self.assertFalse(auth_utils.password_needs_rehash(auth_utils.hash_password("pw123456")))
        self.assertFalse(auth_utils.password_needs_rehash(auth_utils.GOOGLE_ONLY_PASSWORD))


def _make_user(email: str = "a@example.com", password: str = "CorrectHorse1") -> dict:
    db = database.get_db()
    try:
        user = User(full_name="A", email=email, hashed_password=auth_utils.hash_password(password))
        db.add(user)
        db.commit()
        db.refresh(user)
        return auth_utils._user_dict(user)
    finally:
        db.close()


class SessionTokenTests(TempDatabaseTestCase):
    """The remember-me cookie is a server-side session that can be revoked."""

    def setUp(self) -> None:
        super().setUp()
        self.user = _make_user()

    def test_round_trip(self) -> None:
        token = auth_utils.create_session_token(self.user)
        self.assertEqual(auth_utils.validate_session_token(token), self.user)

    def test_only_the_hash_is_stored(self) -> None:
        token = auth_utils.create_session_token(self.user)
        db = database.get_db()
        try:
            stored = [row.token_hash for row in db.query(UserSession).all()]
        finally:
            db.close()
        self.assertEqual(stored, [auth_utils._token_hash(token)])
        self.assertNotIn(token, stored)

    def test_unknown_or_tampered_tokens_are_rejected(self) -> None:
        token = auth_utils.create_session_token(self.user)
        for bad in ("", "x", token[:-1] + ("A" if token[-1] != "A" else "B"), "a" * 300):
            with self.subTest(token=bad[:12]):
                self.assertIsNone(auth_utils.validate_session_token(bad))

    def test_signing_out_revokes_a_copied_cookie(self) -> None:
        token = auth_utils.create_session_token(self.user)
        auth_utils.revoke_session_token(token)
        self.assertIsNone(auth_utils.validate_session_token(token))

    def test_expired_sessions_are_rejected(self) -> None:
        token = auth_utils.create_session_token(self.user)
        db = database.get_db()
        try:
            row = db.get(UserSession, auth_utils._token_hash(token))
            row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            db.commit()
        finally:
            db.close()
        self.assertIsNone(auth_utils.validate_session_token(token))

    def test_password_reset_revokes_every_session(self) -> None:
        tokens = [auth_utils.create_session_token(self.user) for _ in range(2)]
        reset = auth_utils.create_password_reset_token("a@example.com")
        ok, err = auth_utils.use_password_reset_token(reset, "BrandNewPass1")
        self.assertTrue(ok, err)
        for token in tokens:
            self.assertIsNone(auth_utils.validate_session_token(token))

    def test_deleted_account_sessions_stop_working(self) -> None:
        token = auth_utils.create_session_token(self.user)
        db = database.get_db()
        try:
            db.query(UserSession).filter_by(user_id=self.user["id"]).delete()
            db.delete(db.get(User, self.user["id"]))
            db.commit()
        finally:
            db.close()
        self.assertIsNone(auth_utils.validate_session_token(token))

    def test_a_session_issued_under_an_old_version_is_rejected(self) -> None:
        token = auth_utils.create_session_token(self.user)
        db = database.get_db()
        try:
            user = db.get(User, self.user["id"])
            user.session_version = 5  # without deleting rows: the version alone must count
            db.commit()
        finally:
            db.close()
        self.assertIsNone(auth_utils.validate_session_token(token))


class RevalidateSessionTests(TempDatabaseTestCase):
    """An open tab is signed out once its account's password changes elsewhere."""

    def setUp(self) -> None:
        super().setUp()
        self.user = _make_user()
        self.state: dict = {"user": dict(self.user)}
        patcher = patch.object(auth_utils.st, "session_state", self.state)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_valid_session_is_kept(self) -> None:
        self.assertFalse(auth_utils.revalidate_session_user())
        self.assertIn("user", self.state)

    def test_password_reset_elsewhere_signs_this_tab_out(self) -> None:
        reset = auth_utils.create_password_reset_token("a@example.com")
        auth_utils.use_password_reset_token(reset, "BrandNewPass1")
        self.assertTrue(auth_utils.revalidate_session_user())
        self.assertNotIn("user", self.state)

    def test_deleted_account_signs_this_tab_out(self) -> None:
        db = database.get_db()
        try:
            db.delete(db.get(User, self.user["id"]))
            db.commit()
        finally:
            db.close()
        self.assertTrue(auth_utils.revalidate_session_user())
        self.assertNotIn("user", self.state)


class AuthenticateTests(TempDatabaseTestCase):
    def setUp(self) -> None:
        super().setUp()
        _make_user()

    def test_correct_and_wrong_passwords(self) -> None:
        self.assertIsNotNone(auth_utils.authenticate_user("A@Example.com", "CorrectHorse1"))
        self.assertIsNone(auth_utils.authenticate_user("a@example.com", "wrong-password"))

    def test_signing_in_upgrades_an_old_hash(self) -> None:
        import bcrypt

        legacy = bcrypt.hashpw(b"Legacy-pass-1", bcrypt.gensalt(rounds=4)).decode()
        db = database.get_db()
        db.add(User(full_name="L", email="legacy@example.com", hashed_password=legacy))
        db.commit()
        db.close()

        self.assertIsNone(auth_utils.authenticate_user("legacy@example.com", "wrong-pass-1"))
        db = database.get_db()
        try:
            stored = db.query(User).filter(User.email == "legacy@example.com").one()
            self.assertEqual(stored.hashed_password, legacy)  # a failed attempt changes nothing
        finally:
            db.close()

        self.assertIsNotNone(auth_utils.authenticate_user("legacy@example.com", "Legacy-pass-1"))
        db = database.get_db()
        try:
            stored = db.query(User).filter(User.email == "legacy@example.com").one()
            self.assertTrue(stored.hashed_password.startswith("bcrypt-sha256$"))
            self.assertTrue(auth_utils.verify_password("Legacy-pass-1", stored.hashed_password))
        finally:
            db.close()
        self.assertIsNotNone(auth_utils.authenticate_user("legacy@example.com", "Legacy-pass-1"))

    def test_unknown_email_still_runs_bcrypt(self) -> None:
        """Otherwise a fast failure would tell an attacker which emails are registered."""
        with patch.object(auth_utils, "verify_password", return_value=False) as verify:
            self.assertIsNone(auth_utils.authenticate_user("nobody@example.com", "pw123456"))
        verify.assert_called_once_with("pw123456", auth_utils._DUMMY_HASH)

    def test_google_only_accounts_cannot_use_the_sentinel_as_a_password(self) -> None:
        db = database.get_db()
        db.add(
            User(
                full_name="G",
                email="g@example.com",
                hashed_password=auth_utils.GOOGLE_ONLY_PASSWORD,
                google_id="g1",
            )
        )
        db.commit()
        db.close()
        self.assertIsNone(
            auth_utils.authenticate_user("g@example.com", auth_utils.GOOGLE_ONLY_PASSWORD)
        )


class LoginThrottleTests(TempDatabaseTestCase):
    """Throttling is per client, which a client cannot choose, and never locks the owner out."""

    def _as_client(self, ip: str):
        return patch.object(auth_utils, "_client_fingerprint", return_value=ip)

    def test_five_failures_lock_the_account_for_that_client_only(self) -> None:
        with self._as_client("203.0.113.9"):
            for _ in range(auth_utils._LOGIN_MAX_ATTEMPTS):
                self.assertTrue(auth_utils.check_login_throttle("victim@example.com")[0])
                auth_utils.record_login_failure("victim@example.com")
            allowed, retry_after = auth_utils.check_login_throttle("victim@example.com")
            self.assertFalse(allowed)
            self.assertGreater(retry_after, 0)
        # The owner, on another network, is not locked out by the attacker.
        with self._as_client("198.51.100.7"):
            self.assertTrue(auth_utils.check_login_throttle("victim@example.com")[0])

    def test_many_failures_from_many_clients_slow_down_but_never_lock(self) -> None:
        for i in range(auth_utils._LOGIN_ACCOUNT_SLOWDOWN_AFTER):
            with self._as_client(f"192.0.2.{i}"):
                auth_utils.record_login_failure("victim@example.com")
        with (
            self._as_client("198.51.100.7"),
            patch.object(auth_utils.time, "sleep") as sleep,
        ):
            allowed, _ = auth_utils.check_login_throttle("victim@example.com")
        self.assertTrue(allowed)
        sleep.assert_called_once_with(auth_utils._LOGIN_SLOWDOWN_SECONDS)

    def test_one_client_guessing_across_accounts_is_stopped(self) -> None:
        with self._as_client("203.0.113.9"):
            for i in range(auth_utils._LOGIN_CLIENT_MAX_ATTEMPTS):
                auth_utils.record_login_failure(f"user{i}@example.com")
            self.assertFalse(auth_utils.check_login_throttle("fresh@example.com")[0])

    def test_signing_in_to_your_own_account_does_not_reset_the_client_limit(self) -> None:
        with self._as_client("203.0.113.9"):
            for i in range(auth_utils._LOGIN_CLIENT_MAX_ATTEMPTS):
                auth_utils.record_login_failure(f"user{i}@example.com")
            auth_utils.clear_login_failures("attacker@example.com")
            self.assertFalse(auth_utils.check_login_throttle("fresh@example.com")[0])

    def test_limits_are_shared_across_processes(self) -> None:
        with self._as_client("203.0.113.9"):
            for _ in range(auth_utils._LOGIN_MAX_ATTEMPTS):
                auth_utils.record_login_failure("victim@example.com")
            # A new engine is what another replica behind the load balancer would have.
            database.configure_engine(database.engine.url.render_as_string(hide_password=False))
            self.assertFalse(auth_utils.check_login_throttle("victim@example.com")[0])


class ResetAndSignupThrottleTests(TempDatabaseTestCase):
    def test_reset_requests_are_limited_per_client(self) -> None:
        with patch.object(auth_utils, "_client_fingerprint", return_value="203.0.113.9"):
            for _ in range(auth_utils._RESET_MAX_ATTEMPTS):
                self.assertTrue(auth_utils.check_password_reset_throttle("v@example.com")[0])
                auth_utils.record_password_reset_attempt("v@example.com")
            self.assertFalse(auth_utils.check_password_reset_throttle("v@example.com")[0])
        with patch.object(auth_utils, "_client_fingerprint", return_value="198.51.100.7"):
            self.assertTrue(auth_utils.check_password_reset_throttle("v@example.com")[0])

    def test_signups_are_limited_per_client(self) -> None:
        with patch.object(auth_utils, "_client_fingerprint", return_value="203.0.113.9"):
            for i in range(auth_utils._SIGNUP_MAX_PER_CLIENT):
                user, err = auth_utils.create_user("N", f"n{i}@example.com", "GoodPassword1")
                self.assertIsNotNone(user, err)
            user, err = auth_utils.create_user("N", "one-more@example.com", "GoodPassword1")
        self.assertIsNone(user)
        self.assertIn("Too many accounts", err)


if __name__ == "__main__":
    unittest.main()
