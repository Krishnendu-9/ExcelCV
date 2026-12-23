"""Test setup: every test runs against a throwaway database, never data/excelcv.db, and
never reads the developer's .env.

tests/__init__.py imports this, so it runs under pytest and unittest alike, before any test
module is imported, and src.database builds its engine on the temporary file. Tests that
need an empty database of their own use tests/temp_db.TempDatabaseTestCase on top of this.
"""

import atexit
import os
import secrets
import shutil
import tempfile

import dotenv

# src.config loads .env when it is first imported. CI has no .env, so a local run that read
# one could pass where CI fails: it did, when tests that start the app passed only because
# the local .env set SESSION_SECRET. It would also hand tests real SMTP and OAuth
# credentials. src.config is imported after this line, so it binds this no-op instead.
dotenv.load_dotenv = lambda *args, **kwargs: False

_TMP_DIR = tempfile.mkdtemp(prefix="excelcv-tests-")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DIR}/suite.db"
# Tests never talk to Gemini: no key means any call that slipped past a stub fails
# with AIConfigError instead of reaching the network.
os.environ["GOOGLE_API_KEY"] = ""
# The app refuses to start without a strong secret. Tests that check that refusal set or
# clear it themselves.
os.environ["SESSION_SECRET"] = secrets.token_hex(32)
atexit.register(shutil.rmtree, _TMP_DIR, ignore_errors=True)

from src import database  # noqa: E402  Imported after the settings above, on purpose.

database.init_db()
