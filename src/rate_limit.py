"""Rate limits shared by every app process, stored in the database.

Each limit is a fixed-window counter: one row per (key, window), raised with a single
atomic INSERT ... ON CONFLICT DO UPDATE ... RETURNING statement. SQLite (3.35+) and
Postgres both support it, so two processes behind the load balancer can never both read
the same count and both let a request through. The trade-off of fixed windows is a burst
of up to twice the limit across a window boundary, which these limits tolerate.

Counters used to live in each process's memory, which a restart cleared and which
replicas did not share (docs/KNOWN_ISSUES.md §1, "Related").
"""

from __future__ import annotations

import logging
import random
import time
from dataclasses import dataclass

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError

from src import database
from src.database import RateLimitCounter

_logger = logging.getLogger(__name__)

# Share of calls that also delete expired rows, so the table stays small without a
# scheduled job.
_PURGE_PROBABILITY = 0.01


class RateLimitExceeded(RuntimeError):
    """A request was refused by a limit. The message is safe to show a user."""


@dataclass(frozen=True)
class Limit:
    """At most *max_hits* events per *window_seconds* for one key."""

    max_hits: int
    window_seconds: int


@dataclass(frozen=True)
class Decision:
    allowed: bool
    count: int
    retry_after: int


def _window_start(now: float, window_seconds: int) -> int:
    return int(now // window_seconds) * window_seconds


def _insert(dialect_name: str):
    if dialect_name == "postgresql":
        return pg_insert
    if dialect_name == "sqlite":
        return sqlite_insert
    raise RuntimeError(f"Rate limiting has no atomic upsert for the {dialect_name} dialect.")


def _maybe_purge(now: int) -> None:
    if random.random() >= _PURGE_PROBABILITY:
        return
    with database.engine.begin() as conn:
        conn.execute(delete(RateLimitCounter).where(RateLimitCounter.expires_at < now))


def hit(key: str, limit: Limit, *, now: float | None = None) -> Decision:
    """Count one event for *key* and say whether it is within *limit*.

    The event is counted even when it is refused, so a client that keeps trying stays
    refused until the window ends.
    """
    now = time.time() if now is None else now
    start = _window_start(now, limit.window_seconds)
    expires = start + limit.window_seconds
    insert = _insert(database.engine.dialect.name)
    stmt = (
        insert(RateLimitCounter)
        .values(key=key, window_start=start, count=1, expires_at=expires)
        .on_conflict_do_update(
            index_elements=["key", "window_start"],
            set_={"count": RateLimitCounter.count + 1},
        )
        .returning(RateLimitCounter.count)
    )
    with database.engine.begin() as conn:
        count = int(conn.execute(stmt).scalar_one())
    _maybe_purge(int(now))
    allowed = count <= limit.max_hits
    retry_after = 0 if allowed else max(1, int(expires - now))
    return Decision(allowed=allowed, count=count, retry_after=retry_after)


def peek(key: str, limit: Limit, *, now: float | None = None) -> Decision:
    """Return the decision for *key*'s current window without counting an event."""
    now = time.time() if now is None else now
    start = _window_start(now, limit.window_seconds)
    with database.engine.connect() as conn:
        count = conn.execute(
            select(RateLimitCounter.count).where(
                RateLimitCounter.key == key, RateLimitCounter.window_start == start
            )
        ).scalar_one_or_none()
    count = int(count or 0)
    allowed = count < limit.max_hits
    retry_after = 0 if allowed else max(1, int(start + limit.window_seconds - now))
    return Decision(allowed=allowed, count=count, retry_after=retry_after)


def reset(key: str) -> None:
    """Forget every window of *key* (for example after a successful sign-in)."""
    with database.engine.begin() as conn:
        conn.execute(delete(RateLimitCounter).where(RateLimitCounter.key == key))


def claim_once(key: str, ttl_seconds: int, *, now: float | None = None) -> bool:
    """Return True the first time *key* is claimed, False on every later claim.

    Used for single-use values such as OAuth state nonces. The row's primary key makes
    the claim atomic across processes; it is kept for *ttl_seconds*, which must outlive
    the value it guards.
    """
    now = time.time() if now is None else now
    row = RateLimitCounter(key=key, window_start=0, count=1, expires_at=int(now) + ttl_seconds)
    session = database.get_db()
    try:
        session.add(row)
        session.commit()
        return True
    except IntegrityError:
        session.rollback()
        # Take over an expired claim. The WHERE clause makes this atomic too: if two
        # processes race for the same expired row, only one UPDATE matches it.
        result = session.execute(
            update(RateLimitCounter)
            .where(
                RateLimitCounter.key == key,
                RateLimitCounter.window_start == 0,
                RateLimitCounter.expires_at < now,
            )
            .values(expires_at=int(now) + ttl_seconds, count=RateLimitCounter.count + 1)
        )
        session.commit()
        return bool(getattr(result, "rowcount", 0) == 1)
    finally:
        session.close()
