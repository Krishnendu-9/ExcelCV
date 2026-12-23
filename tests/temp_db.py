"""A throwaway SQLite database for tests that touch the database.

The app's engine is pointed at a fresh file migrated to the latest revision, so tests
exercise the same schema production runs, and never touch data/excelcv.db.
"""

import gc
import tempfile
import unittest
from pathlib import Path

from src import database


class TempDatabaseTestCase(unittest.TestCase):
    """Each test gets an empty, fully migrated database."""

    def setUp(self) -> None:
        super().setUp()
        self._tmp = tempfile.TemporaryDirectory()
        self._original_url = database.engine.url.render_as_string(hide_password=False)
        database.configure_engine(f"sqlite:///{Path(self._tmp.name) / 'test.db'}")
        database.init_db()
        self.addCleanup(self._restore)

    def _restore(self) -> None:
        database.configure_engine(self._original_url)
        gc.collect()  # Let SQLite release the file before the directory is removed.
        self._tmp.cleanup()


def ensure_user(user: dict) -> None:
    """Make *user* (a session user dict) exist in the current database.

    The app checks on every run that the signed-in user still exists and that their
    session_version matches (auth_utils.revalidate_session_user), so a test that signs
    in a made-up user must also create it.
    """
    from src.database import User

    db = database.get_db()
    try:
        if db.get(User, user["id"]) is None:
            db.add(
                User(
                    id=user["id"],
                    email=user["email"],
                    full_name=user.get("full_name", "Test User"),
                    hashed_password="test-not-a-hash",
                    session_version=int(user.get("session_version", 0) or 0),
                )
            )
            db.commit()
    finally:
        db.close()
