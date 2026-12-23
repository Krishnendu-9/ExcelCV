"""Fixes from the manual test-sheet review (2026-12-23).

Reset links use the app's public address, a server without SMTP doesn't tell visitors
how it is configured, deletes on the history pages only touch the signed-in user's rows,
emails are checked the same way at sign-up and in Settings, scores are coloured the same
on every page, and the score explanation names the metrics it averaged.
"""

import os
import unittest
from pathlib import Path
from unittest import mock

from src import config, database
from src.auth_utils import email_problem, hash_password
from src.database import Analysis, User
from tests.temp_db import TempDatabaseTestCase, ensure_user

_REPO_ROOT = Path(__file__).resolve().parent.parent


class AppUrlTests(unittest.TestCase):
    def _app_url(self, **env: str) -> str:
        keys = {"APP_URL": "", "GOOGLE_REDIRECT_URI": ""}
        keys.update(env)
        with mock.patch.dict(os.environ, keys):
            return config.app_url()

    def test_app_url_wins_and_loses_its_trailing_slash(self) -> None:
        url = self._app_url(APP_URL="https://cv.example.com/", GOOGLE_REDIRECT_URI="http://x")
        self.assertEqual(url, "https://cv.example.com")

    def test_falls_back_to_google_redirect_then_local_streamlit(self) -> None:
        self.assertEqual(self._app_url(GOOGLE_REDIRECT_URI="http://h:8080"), "http://h:8080")
        self.assertEqual(self._app_url(), "http://localhost:8501")

    def test_docker_compose_points_reset_links_at_the_load_balancer(self) -> None:
        compose = (_REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn("APP_URL: ${APP_URL:-http://localhost:8080}", compose)

    def test_reset_page_hides_server_configuration(self) -> None:
        source = (_REPO_ROOT / "src" / "ui" / "auth_page.py").read_text(encoding="utf-8")
        branch = source.index("elif not is_email_configured():")
        warning = source.index("st.warning(", branch)
        shown = source[warning : source.index("else:", warning)]
        self.assertIn("isn't available", shown)
        self.assertNotIn("SMTP", shown)
        self.assertNotIn(".env", shown)


class EmailProblemTests(unittest.TestCase):
    def test_accepts_ordinary_addresses(self) -> None:
        for email in ("you@example.com", " A.B+tag@mail.example.co.uk "):
            self.assertIsNone(email_problem(email), email)

    def test_rejects_malformed_addresses(self) -> None:
        for email in ("", "you", "you@", "@example.com", "you@example", "y u@example.com"):
            self.assertIsNotNone(email_problem(email), email)
        for email in ("you@.example.com", "you@example.com.", "a@b@example.com"):
            self.assertIsNotNone(email_problem(email), email)

    def test_rejects_addresses_longer_than_the_standard_allows(self) -> None:
        self.assertIsNotNone(email_problem("a" * 250 + "@x.io"))


class ChangeEmailTests(TempDatabaseTestCase):
    def test_settings_refuses_a_malformed_email(self) -> None:
        from src.ui.settings_page import _change_email

        db = database.get_db()
        try:
            db.add(
                User(
                    id="u1",
                    email="old@example.com",
                    full_name="Old",
                    hashed_password=hash_password("correct-horse"),
                )
            )
            db.commit()
        finally:
            db.close()

        ok, message = _change_email("u1", "correct-horse", "not-an-email")

        self.assertFalse(ok)
        self.assertEqual(message, email_problem("not-an-email"))
        db = database.get_db()
        try:
            self.assertEqual(db.get(User, "u1").email, "old@example.com")
        finally:
            db.close()


class ScopedDeleteTests(TempDatabaseTestCase):
    def _add_analysis(self, analysis_id: str, user_id: str) -> None:
        db = database.get_db()
        try:
            db.add(Analysis(id=analysis_id, user_id=user_id, cv_name="cv", job_description="jd"))
            db.commit()
        finally:
            db.close()

    def _ids(self) -> set[str]:
        db = database.get_db()
        try:
            return {row.id for row in db.query(Analysis).all()}
        finally:
            db.close()

    def test_deleting_by_id_leaves_other_users_analyses(self) -> None:
        from src.ui import my_analyses_page

        ensure_user({"id": "u-me", "email": "me@example.com"})
        ensure_user({"id": "u-other", "email": "other@example.com"})
        self._add_analysis("a-mine", "u-me")
        self._add_analysis("a-theirs", "u-other")

        with mock.patch.object(my_analyses_page, "get_session_user", return_value={"id": "u-me"}):
            deleted = my_analyses_page._delete_ids(["a-mine", "a-theirs"])

        self.assertEqual(deleted, 1)
        self.assertEqual(self._ids(), {"a-theirs"})

    def test_nothing_is_deleted_when_signed_out(self) -> None:
        from src.ui import my_analyses_page

        ensure_user({"id": "u-me", "email": "me@example.com"})
        self._add_analysis("a-mine", "u-me")

        with mock.patch.object(my_analyses_page, "get_session_user", return_value=None):
            self.assertEqual(my_analyses_page._delete_ids(["a-mine"]), 0)
        self.assertEqual(self._ids(), {"a-mine"})

    def test_cv_and_comparison_deletes_filter_on_the_owner(self) -> None:
        for page, model in (("my_cvs_page", "CV"), ("my_comparisons_page", "Comparison")):
            source = (_REPO_ROOT / "src" / "ui" / f"{page}.py").read_text(encoding="utf-8")
            self.assertIn(f"{model}.user_id == owner_id", source, page)


class ScoreColourTests(unittest.TestCase):
    def test_every_page_uses_the_same_bands(self) -> None:
        from src.ui.common import get_score_color_class
        from src.ui.compare_report import _score_tier_class
        from src.ui.list_pages import score_badge_html

        for score, tier, list_tier in (
            (80, "good", "good"),
            (79, "medium", "mid"),
            (59, "low", "low"),
        ):
            self.assertEqual(get_score_color_class(score), f"score-{tier}")
            self.assertEqual(_score_tier_class(score), f"score-{tier}")
            self.assertIn(f"lp-score--{list_tier}", score_badge_html(score))


class ScoreExplanationTests(unittest.TestCase):
    def test_names_bullets_consistency_only_when_it_was_averaged(self) -> None:
        from src.ui.report import _build_score_breakdown_html

        with_bullets = _build_score_breakdown_html({"content_average": 70}, True)
        without = _build_score_breakdown_html({"content_average": 70}, False)

        self.assertIn("and Bullets Consistency", with_bullets)
        self.assertNotIn("Bullets Consistency", without)


class SessionCookieTests(unittest.TestCase):
    """Sign-in reruns at once, so the cookie is written later, by a run that completes."""

    def test_cookie_is_queued_written_later_and_dropped_on_logout(self) -> None:
        from src import auth_utils

        session: dict = {}
        written: list[str] = []
        user = {"id": "u1", "email": "a@example.com", "session_version": 0}
        with (
            mock.patch.dict(os.environ, {"ENABLE_PERSISTENT_LOGIN": "1"}),
            mock.patch.object(auth_utils.st, "session_state", session),
            mock.patch.object(auth_utils, "create_session_token", return_value="tok"),
            mock.patch.object(auth_utils, "_write_browser_cookie", side_effect=written.append),
        ):
            auth_utils.login_user(user)
            auth_utils.set_session_cookie(user)
            self.assertEqual(written, [])  # not in the run that is about to rerun

            auth_utils.write_session_cookie()
            self.assertEqual(len(written), 1)
            self.assertTrue(written[0].startswith("excelcv_session=tok;"))

            auth_utils.logout_user()
            auth_utils.write_session_cookie()
            self.assertEqual(len(written), 1)

    def test_app_writes_the_cookie_on_every_completed_run(self) -> None:
        source = (_REPO_ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("    write_session_cookie()\n", source)


if __name__ == "__main__":
    unittest.main()
