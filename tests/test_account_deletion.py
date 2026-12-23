"""Account data on the Settings page: deletion removes everything that names the person, as
the privacy policy says, and the account name is shown as text.

That includes the throttling counters keyed on the email address, which would otherwise
outlive the account until their window ran out.
"""

from src import database, rate_limit
from src.database import RateLimitCounter, User
from src.ui.settings_page import _delete_account
from tests.temp_db import TempDatabaseTestCase, ensure_user

_LIMIT = rate_limit.Limit(5, 900)


def _keys() -> set[str]:
    db = database.get_db()
    try:
        return {row.key for row in db.query(RateLimitCounter).all()}
    finally:
        db.close()


class AccountDeletionTests(TempDatabaseTestCase):
    def test_deleting_an_account_removes_counters_that_name_its_email(self) -> None:
        # The underscore is a LIKE wildcard: the other account must survive.
        ensure_user({"id": "u-gone", "email": "a_b@example.com"})
        ensure_user({"id": "u-kept", "email": "axb@example.com"})
        gone = [
            "login:email:a_b@example.com",
            "reset:email:a_b@example.com",
            "login:email+client:a_b@example.com|203.0.113.7",
            "reset:email+client:a_b@example.com|203.0.113.7",
        ]
        kept = [
            "login:email:axb@example.com",
            "login:email+client:axb@example.com|203.0.113.7",
            "login:client:203.0.113.7",
        ]
        for key in gone + kept:
            rate_limit.hit(key, _LIMIT)

        ok, _message = _delete_account("u-gone")

        self.assertTrue(ok)
        self.assertEqual(_keys(), set(kept))
        db = database.get_db()
        try:
            self.assertIsNone(db.get(User, "u-gone"))
            self.assertIsNotNone(db.get(User, "u-kept"))
        finally:
            db.close()


class AccountNameRenderingTests(TempDatabaseTestCase):
    """A display name is free text from sign-up: pages must show it, not run it as HTML."""

    def test_name_with_markup_is_escaped_in_header_and_settings(self) -> None:
        from streamlit.testing.v1 import AppTest

        from tests.repo_files import REPO_ROOT

        user = {"id": "u-markup", "email": "markup@example.com", "full_name": "<b>Al</b> <i>X"}
        ensure_user(user)
        at = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=60)
        at.session_state["user"] = user
        at.query_params["page"] = "settings"
        at.run()
        self.assertFalse(at.exception)
        bodies = "\n".join(m.value for m in at.markdown)
        self.assertFalse("<b>Al" in bodies, "the name was rendered as HTML")
        self.assertIn("&lt;b&gt;Al", bodies)
        # Sign-up never confirms the address, so nothing may call it verified.
        self.assertFalse("Verified" in bodies, "the email is labelled Verified")
