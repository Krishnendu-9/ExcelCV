"""Test setup: every test runs against a throwaway database, never data/excelcv.db.

tests/__init__.py imports this, so it runs under pytest and unittest alike, before any test
module is imported, and src.database builds its engine on the temporary file. Tests that
need an empty database of their own use tests/temp_db.TempDatabaseTestCase on top of this.
"""

import atexit
import os
import shutil
import tempfile

_TMP_DIR = tempfile.mkdtemp(prefix="excelcv-tests-")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DIR}/suite.db"
# Tests never talk to Gemini: no key means any call that slipped past a stub fails
# with AIConfigError instead of reaching the network.
os.environ["GOOGLE_API_KEY"] = ""
atexit.register(shutil.rmtree, _TMP_DIR, ignore_errors=True)

from src import database  # noqa: E402  Imported after DATABASE_URL is set, on purpose.

database.init_db()
