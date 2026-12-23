"""Database backend selection: Neon Postgres when ``NEONDB`` is set, local SQLite otherwise.

Everything that stores data goes through ``connect()``, which yields a connection whose
``execute(sql, params)`` accepts ``?`` placeholders on both backends and returns rows that
behave like dicts (``row["col"]``, ``dict(row)``).
"""

from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import contextmanager
from typing import Any, Iterator
from urllib.parse import urlsplit

from app.core import settings  # noqa: F401  (loads .env into os.environ)
from app.core.paths import APPLICATIONS_DB_PATH, DATA_DIR

DATABASE_URL_KEYS = ("NEONDB", "DATABASE_URL")


def database_url() -> str:
    """Postgres connection string from ``.env`` (``NEONDB`` first, then ``DATABASE_URL``)."""
    for key in DATABASE_URL_KEYS:
        value = (os.getenv(key) or "").strip()
        if value:
            return value
    return ""


def is_postgres() -> bool:
    return database_url().startswith(("postgres://", "postgresql://"))


def sqlalchemy_url() -> str:
    """The same Postgres URL in the form SQLAlchemy expects for the psycopg 3 driver."""
    url = database_url()
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def describe() -> str:
    """Where data is stored, safe to show in the UI or logs (no credentials)."""
    if is_postgres():
        parts = urlsplit(database_url())
        return f"postgres://{parts.hostname}{parts.path}"
    return str(APPLICATIONS_DB_PATH)


# Neon's pooled endpoint runs PgBouncer, so server-side prepared statements are turned off.
PG_CONNECT_KWARGS: dict[str, Any] = {"prepare_threshold": None, "connect_timeout": 15}

_pool = None
_pool_url = ""
_pool_lock = threading.Lock()


def _get_pool():
    global _pool, _pool_url
    url = database_url()
    with _pool_lock:
        if _pool is None or _pool_url != url:
            from psycopg.rows import dict_row
            from psycopg_pool import ConnectionPool

            if _pool is not None:
                _pool.close()
            _pool = ConnectionPool(
                url,
                min_size=1,
                max_size=5,
                max_idle=240,  # Neon suspends idle compute; don't hold stale sockets.
                kwargs={**PG_CONNECT_KWARGS, "row_factory": dict_row},
                check=ConnectionPool.check_connection,
                open=True,
            )
            _pool_url = url
        return _pool


class _PgConnection:
    """Thin adapter so the SQLite-style ``?`` placeholders work against Postgres."""

    def __init__(self, conn):
        self._conn = conn

    def execute(self, sql: str, params: Any = ()):
        return self._conn.execute(sql.replace("?", "%s"), tuple(params) if params else None)


@contextmanager
def connect() -> Iterator[Any]:
    """Open a connection; commits on success, rolls back on error, then releases it."""
    if is_postgres():
        with _get_pool().connection() as conn:  # commits / rolls back on exit
            yield _PgConnection(conn)
        return

    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(str(APPLICATIONS_DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    try:
        with conn:  # commits / rolls back
            yield conn
    finally:
        conn.close()


def like_operator() -> str:
    """Case-insensitive LIKE on both backends (SQLite's LIKE already ignores ASCII case)."""
    return "ILIKE" if is_postgres() else "LIKE"
