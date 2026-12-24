"""Saved records and account changes live in src/services, scoped to their owner.

The pages used to query the database themselves; now they call src/services/records.py
and src/services/accounts.py, and a test keeps database access out of the page modules.
"""

import re
import time
import unittest
from pathlib import Path
from unittest import mock

from src import database
from src.auth_utils import GOOGLE_ONLY_PASSWORD, hash_password, verify_password
from src.database import CV, Comparison, User
from src.services import accounts, records
from tests.temp_db import TempDatabaseTestCase, ensure_user

_REPO_ROOT = Path(__file__).resolve().parent.parent


def _two_users() -> None:
    ensure_user({"id": "u-me", "email": "me@example.com"})
    ensure_user({"id": "u-other", "email": "other@example.com"})


class SavedCVTests(TempDatabaseTestCase):
    def setUp(self) -> None:
        super().setUp()
        _two_users()

    def _save(self, user_id: str, title: str, cv_id: str | None = None) -> str:
        return records.save_cv(user_id, cv_id, title=title, template="classic", data={"t": title})

    def test_save_adds_then_updates_the_same_cv(self) -> None:
        cv_id = self._save("u-me", "First")
        self.assertEqual(self._save("u-me", "Renamed", cv_id), cv_id)

        cvs = records.list_cvs("u-me")
        self.assertEqual(
            [(c.id, c.title, c.data) for c in cvs], [(cv_id, "Renamed", {"t": "Renamed"})]
        )

    def test_saving_with_another_users_id_adds_a_new_cv(self) -> None:
        theirs = self._save("u-other", "Theirs")

        mine = self._save("u-me", "Mine", theirs)

        self.assertNotEqual(mine, theirs)
        self.assertEqual(records.get_cv("u-other", theirs).title, "Theirs")
        self.assertEqual(records.get_cv("u-me", mine).title, "Mine")

    def test_reads_and_deletes_only_touch_the_owners_cvs(self) -> None:
        theirs = self._save("u-other", "Theirs")

        self.assertEqual(records.list_cvs("u-me"), [])
        self.assertIsNone(records.get_cv("u-me", theirs))
        self.assertFalse(records.delete_cv("u-me", theirs))
        self.assertTrue(records.delete_cv("u-other", theirs))
        self.assertEqual(records.list_cvs("u-other"), [])

    def test_list_is_most_recently_edited_first_and_empty_without_a_user(self) -> None:
        older = self._save("u-me", "Older")
        time.sleep(0.01)
        newer = self._save("u-me", "Newer")
        time.sleep(0.01)
        self._save("u-me", "Older edited", older)

        self.assertEqual([c.id for c in records.list_cvs("u-me")], [older, newer])
        self.assertEqual(records.list_cvs(""), [])

    def test_a_failed_save_rolls_back_and_raises(self) -> None:
        with self.assertRaises(Exception):
            records.save_cv("u-missing", None, title="x", template="classic", data={})
        db = database.get_db()
        try:
            self.assertEqual(db.query(CV).count(), 0)
        finally:
            db.close()


class AnalysisRecordTests(TempDatabaseTestCase):
    def test_save_list_and_delete_are_scoped_to_the_owner(self) -> None:
        _two_users()
        first = records.save_analysis(
            "u-me", cv_name="a.pdf", job_description="jd", result={"match_score": 71.5}
        )
        time.sleep(0.01)
        second = records.save_analysis("u-me", cv_name="b.pdf", job_description="jd", result={})
        theirs = records.save_analysis("u-other", cv_name="c.pdf", job_description="jd", result={})

        mine = records.list_analyses("u-me")
        self.assertEqual([a.id for a in mine], [second, first])
        self.assertEqual(mine[1].match_score, 71.5)
        self.assertEqual(mine[0].match_score, 0)

        self.assertEqual(records.delete_analyses("u-me", [first, theirs, ""]), 1)
        self.assertEqual(records.delete_analyses("u-me", []), 0)
        self.assertEqual(records.delete_analyses("", [second]), 0)
        self.assertEqual([a.id for a in records.list_analyses("u-other")], [theirs])


class ComparisonRecordTests(TempDatabaseTestCase):
    def test_save_records_the_top_row_and_reads_are_scoped(self) -> None:
        _two_users()
        rows = [
            {"Resume": "best.pdf", "Final Score": 88},
            {"Resume": "next.pdf", "Final Score": 70},
        ]
        cmp_id = records.save_comparison(
            "u-me", job_description="jd", rows=rows, errors=["e"], warnings=["w"]
        )

        saved = records.get_comparison("u-me", cmp_id)
        self.assertEqual(
            (
                saved.top_resume_name,
                saved.top_score,
                saved.resume_count,
                saved.errors,
                saved.warnings,
            ),
            ("best.pdf", 88.0, 2, ["e"], ["w"]),
        )
        self.assertEqual([c.id for c in records.list_comparisons("u-me")], [cmp_id])
        self.assertIsNone(records.get_comparison("u-other", cmp_id))
        self.assertEqual(records.list_comparisons("u-other"), [])
        self.assertFalse(records.delete_comparison("u-other", cmp_id))
        self.assertTrue(records.delete_comparison("u-me", cmp_id))

    def test_counts_each_kind_for_one_user(self) -> None:
        _two_users()
        records.save_cv("u-me", None, title="cv", template="classic", data={})
        records.save_analysis("u-me", cv_name="a", job_description="jd", result={})
        records.save_analysis("u-me", cv_name="b", job_description="jd", result={})
        records.save_comparison("u-other", job_description="jd", rows=[])

        self.assertEqual(records.count_records("u-me"), {"cvs": 1, "analyses": 2, "comparisons": 0})
        db = database.get_db()
        try:
            self.assertEqual(db.query(Comparison).one().top_resume_name, "")
        finally:
            db.close()


class AccountChangeTests(TempDatabaseTestCase):
    def _add_user(
        self, *, password: str | None = "old-password-1", google_id: str | None = None
    ) -> None:
        db = database.get_db()
        try:
            db.add(
                User(
                    id="u1",
                    email="u1@example.com",
                    full_name="U One",
                    hashed_password=hash_password(password) if password else GOOGLE_ONLY_PASSWORD,
                    google_id=google_id,
                )
            )
            db.commit()
        finally:
            db.close()

    def test_change_password_moves_the_account_to_a_new_session_version(self) -> None:
        self._add_user()

        ok, _message, version = accounts.change_password("u1", "old-password-1", "new-password-2")

        self.assertTrue(ok)
        user = accounts.load_user("u1")
        self.assertEqual(user.session_version, version)
        self.assertEqual(version, 1)
        self.assertTrue(verify_password("new-password-2", user.hashed_password))

    def test_change_password_refusals_change_nothing(self) -> None:
        self._add_user()
        cases = [
            ("u-missing", "old-password-1", "new-password-2", "User not found."),
            ("u1", "wrong", "new-password-2", "Current password is incorrect."),
        ]
        for user_id, current, new, message in cases:
            self.assertEqual(
                accounts.change_password(user_id, current, new), (False, message, None)
            )
        ok, _message, version = accounts.change_password("u1", "old-password-1", "short")
        self.assertEqual((ok, version), (False, None))
        self.assertTrue(verify_password("old-password-1", accounts.load_user("u1").hashed_password))

    def test_google_only_accounts_cannot_change_password_or_unlink(self) -> None:
        self._add_user(password=None, google_id="g-1")

        self.assertFalse(accounts.change_password("u1", "x", "new-password-2")[0])
        ok, message = accounts.disconnect_google("u1")

        self.assertFalse(ok)
        self.assertIn("lock you out", message)
        self.assertEqual(accounts.load_user("u1").google_id, "g-1")

    def test_disconnect_google_unlinks_a_password_account(self) -> None:
        self._add_user(google_id="g-1")

        self.assertEqual(accounts.disconnect_google("u1"), (True, "Google account disconnected."))
        self.assertIsNone(accounts.load_user("u1").google_id)
        self.assertEqual(accounts.disconnect_google("u1")[1], "Google account is not connected.")
        self.assertEqual(accounts.disconnect_google("u-missing")[1], "User not found.")

    def test_change_email_rejects_a_taken_address_and_takes_a_free_one(self) -> None:
        self._add_user()
        ensure_user({"id": "u2", "email": "taken@example.com"})

        self.assertEqual(
            accounts.change_email("u1", "old-password-1", "Taken@Example.com"),
            (False, "This email is already in use."),
        )
        self.assertTrue(accounts.change_email("u1", "old-password-1", " New@Example.com ")[0])
        self.assertEqual(accounts.load_user("u1").email, "new@example.com")

    def test_settings_keeps_this_session_signed_in_after_a_password_change(self) -> None:
        from src.ui import settings_page

        self._add_user()
        session = {"user": {"id": "u1", "session_version": 0}}
        with (
            mock.patch.object(settings_page.st, "session_state", session),
            mock.patch.object(settings_page, "set_session_cookie") as set_cookie,
        ):
            ok, _message = settings_page._change_password("u1", "old-password-1", "new-password-2")
            refused, _ = settings_page._change_password("u1", "wrong", "new-password-3")

        self.assertTrue(ok)
        self.assertFalse(refused)
        self.assertEqual(session["user"]["session_version"], 1)
        set_cookie.assert_called_once_with(session["user"])


class PageBoundaryTests(unittest.TestCase):
    def test_pages_do_not_open_database_sessions(self) -> None:
        pages = sorted((_REPO_ROOT / "src" / "ui").glob("*.py"))
        pages.append(_REPO_ROOT / "src" / "cover_letter" / "page.py")
        pattern = re.compile(r"\bget_db\b|\bSessionLocal\b|\.query\(")
        offenders = [
            f"{path.relative_to(_REPO_ROOT)}:{n}"
            for path in pages
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
            if pattern.search(line)
        ]
        self.assertEqual(offenders, [], "use src/services/records.py or accounts.py instead")
