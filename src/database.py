"""Database layer: SQLAlchemy models, the engine, and schema migrations.

The database is SQLite at data/excelcv.db unless DATABASE_URL names another one, for
example postgresql+psycopg://user:pass@db:5432/excelcv. SQLite suits one process on one
machine. Run Postgres when more than one app process serves traffic (see
docker-compose.yml): sessions, rate-limit counters and saved work live here, so every
process has to see the same database.

The schema is owned by the Alembic migrations in migrations/. init_db() brings the
database to the latest revision; see _upgrade_to_head() for databases created before
Alembic was added.
"""

import logging
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from sqlalchemy import (
    JSON,
    BigInteger,
    DateTime,
    Engine,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
    event,
    inspect,
    text,
)
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from src import config as _app_config  # noqa: F401  Loads .env before DATABASE_URL is read.

_logger = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parent.parent
_DB_DIR = _REPO_ROOT / "data"
DB_PATH = str(_DB_DIR / "excelcv.db")

# How long a connection waits for a competing writer before raising "database is
# locked". Python's sqlite3 driver already defaults to 5 s; setting it explicitly keeps
# it independent of driver defaults, and 15 s lets a write queued behind a slow
# comparison save wait instead of failing.
SQLITE_BUSY_TIMEOUT_MS = 15000


def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
    """Configure every new SQLite connection.

    - foreign_keys: enforce FK constraints.
    - busy_timeout: wait for locks instead of failing at once. Set before journal_mode,
      which itself needs a brief lock.
    - journal_mode=WAL: readers no longer block the writer (or the reverse), which
      matters because Streamlit sessions share this engine across threads. WAL is a
      persistent property of the database file and adds -wal / -shm files beside it.
    """
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute(f"PRAGMA busy_timeout={SQLITE_BUSY_TIMEOUT_MS}")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.close()


def create_sqlite_engine(path: str) -> Engine:
    """Create a thread-shared SQLite engine with the connection pragmas above."""
    new_engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    event.listen(new_engine, "connect", _set_sqlite_pragma)
    return new_engine


def database_url() -> str:
    """Return DATABASE_URL, or the SQLite file under data/ when it is not set."""
    return (os.environ.get("DATABASE_URL") or "").strip() or f"sqlite:///{DB_PATH}"


def create_engine_for_url(url: str) -> Engine:
    """Create an engine for *url*: SQLite with the pragmas above, anything else pooled."""
    parsed = make_url(url)
    if parsed.get_backend_name() == "sqlite":
        # Parsed, not sliced out of the string: SQLAlchemy 2.1 percent-encodes a Windows
        # path ("C:\\" becomes "C%3A%5C") when it renders a URL back to a string.
        path = parsed.database or ""
        if path and path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        return create_sqlite_engine(path)
    # pool_pre_ping drops connections the server closed (a Postgres restart, an idle
    # timeout in a proxy) instead of failing the next request that draws one.
    return create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=10)


engine = create_engine_for_url(database_url())
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)


def configure_engine(url: str) -> Engine:
    """Point the app at another database (tests use a temporary SQLite file)."""
    global engine
    engine.dispose()
    engine = create_engine_for_url(url)
    SessionLocal.configure(bind=engine)
    return engine


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    hashed_password: Mapped[str] = mapped_column(
        String(255), nullable=False, default="GOOGLE_OAUTH"
    )
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    google_id: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True, unique=True, index=True
    )
    # Raised on password change, password reset and account deletion. Every session
    # and remember-me cookie records the value it was issued under and stops working
    # once the two differ.
    session_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class UserSession(Base):
    """A remember-me cookie, recorded server-side so it can be revoked.

    The cookie holds a random token; only its SHA-256 is stored here, as with password
    reset tokens. Signing out deletes the row, so a copied cookie stops working at once.
    """

    __tablename__ = "user_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    session_version: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class RateLimitCounter(Base):
    """One fixed-window counter for src/rate_limit.py, shared by every app process."""

    __tablename__ = "rate_limit_counters"

    key: Mapped[str] = mapped_column(String(255), primary_key=True)
    window_start: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Unix time after which the row is no longer needed and may be purged.
    expires_at: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)


class CV(Base):
    __tablename__ = "cvs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False, default="My Resume")
    template: Mapped[str] = mapped_column(String(50), nullable=False, default="classic")
    data: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class Analysis(Base):
    __tablename__ = "analyses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    cv_name: Mapped[str] = mapped_column(String(255), nullable=False)
    job_description: Mapped[str] = mapped_column(Text, nullable=False)
    result: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    match_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class Comparison(Base):
    """A persisted multi-resume comparison run.

    ``rows`` stores the full ranked-row list (including each row's stashed
    ``_analysis`` dict) so the report page can be fully reconstructed from
    just this record — no re-running the analysis, no losing drill-down detail.
    ``errors`` / ``warnings`` are also persisted so partial-failure context
    is preserved when the user revisits a saved comparison.
    """

    __tablename__ = "comparisons"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    job_description: Mapped[str] = mapped_column(Text, nullable=False)
    rows: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    errors: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    warnings: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    resume_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    top_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    top_resume_name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


# The revision that matches the schema create_all() built before Alembic was added.
BASELINE_REVISION = "0001_baseline"


def _alembic_config(bind: Engine):
    from alembic.config import Config

    cfg = Config(str(_REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(_REPO_ROOT / "migrations"))
    cfg.attributes["connection_engine"] = bind
    return cfg


def _upgrade_to_head(bind: Engine) -> None:
    """Run every pending migration on *bind*.

    A database created by create_all() before Alembic was added has the baseline tables
    but no alembic_version table. It is stamped at the baseline first, after adding the
    one column the old hand-written migration used to add, so the upgrade only applies
    what is new.
    """
    from alembic import command

    cfg = _alembic_config(bind)
    tables = set(inspect(bind).get_table_names())
    if "users" in tables and "alembic_version" not in tables:
        columns = {col["name"] for col in inspect(bind).get_columns("users")}
        if "google_id" not in columns:
            with bind.begin() as conn:
                conn.execute(text("ALTER TABLE users ADD COLUMN google_id VARCHAR(255)"))
        _logger.info("Stamping a pre-Alembic database at %s", BASELINE_REVISION)
        command.stamp(cfg, BASELINE_REVISION)
    command.upgrade(cfg, "head")


def init_db() -> None:
    """Bring the database to the latest schema revision."""
    _upgrade_to_head(engine)


def get_db() -> Session:
    return SessionLocal()
