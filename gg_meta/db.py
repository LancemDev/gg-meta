"""Relate connection + query helpers — single source of truth.

Relate is an embedded Cypher graph database. We persist to a single-file store
(``data/gg-meta.rl``) and query it in-process. No server.

Image binaries are NOT stored in the graph; `Image` nodes hold `path`/`url` + metadata.
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

import relate

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_STORE = ROOT / "data" / "gg-meta.rl"


def store_path() -> str:
    """Path to the persistent Relate store (env GG_META_STORE overrides)."""
    return os.environ.get("GG_META_STORE", str(DEFAULT_STORE))


def connect(*, read_only: bool = False, path: str | None = None):
    """Open a Relate connection. Caller closes (or use `session`)."""
    return relate.connect(database=path or store_path(), read_only=read_only)


@contextmanager
def session(*, read_only: bool = True, path: str | None = None) -> Iterator[Any]:
    """Context manager yielding a Relate Connection; closes on exit."""
    conn = connect(read_only=read_only, path=path)
    try:
        yield conn
    finally:
        conn.close()


def query(
    cypher: str,
    params: dict[str, Any] | None = None,
    *,
    read_only: bool = True,
    path: str | None = None,
) -> list[dict[str, Any]]:
    """Run one Cypher statement; return rows as plain dicts."""
    with session(read_only=read_only, path=path) as conn:
        cursor = conn.execute(cypher, params or {})
        return [dict(row) for row in cursor.fetchall()]


def scalar(
    cypher: str,
    params: dict[str, Any] | None = None,
    *,
    read_only: bool = True,
    path: str | None = None,
    default: Any = None,
) -> Any:
    """Run a query expected to return a single cell."""
    rows = query(cypher, params, read_only=read_only, path=path)
    if not rows:
        return default
    first = rows[0]
    return next(iter(first.values()), default) if first else default
