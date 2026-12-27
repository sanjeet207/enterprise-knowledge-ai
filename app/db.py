"""Database connections: a new connection per call (the default) or a shared pool.

Set DB_POOL_MAX to a number above 0 to reuse connections. Each use must be `with db.connect() as conn:`, which commits
when the block ends and returns the connection to the pool. A request that holds one connection while another function
opens a second needs two, so keep DB_POOL_MAX above twice the number of requests you expect at once.
Needs the psycopg-pool package, which is imported only when the pool is switched on.
"""
import threading

import psycopg

from app import config

_pool = None
_lock = threading.Lock()


def _prepare(conn) -> None:
    """Teach each pooled connection the vector type. Before the schema exists there is no such type: skip quietly."""
    from pgvector.psycopg import register_vector
    try:
        register_vector(conn)
    except Exception:  # noqa: BLE001
        conn.rollback()
    else:
        conn.commit()


def _get_pool():
    global _pool
    with _lock:
        if _pool is None:
            from psycopg_pool import ConnectionPool
            _pool = ConnectionPool(config.DATABASE_URL, min_size=1, max_size=config.DB_POOL_MAX, timeout=10.0,
                                   configure=_prepare, open=True)
        return _pool


def connect():
    """A context manager that gives a connection: `with db.connect() as conn:`."""
    if config.DB_POOL_MAX > 0:
        return _get_pool().connection()
    return psycopg.connect(config.DATABASE_URL)


def close() -> None:
    global _pool
    with _lock:
        if _pool is not None:
            _pool.close()
            _pool = None
