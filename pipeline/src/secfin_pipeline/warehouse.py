"""Read-only queries against the warehouse marts (DuckDB or Snowflake)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from secfin_pipeline.settings import Settings


@contextmanager
def connect(settings: Settings) -> Iterator[Any]:
    if settings.warehouse == "snowflake":
        from secfin_pipeline.load import snowflake_connect

        conn = snowflake_connect()
        try:
            yield conn
        finally:
            conn.close()
    else:
        import duckdb

        conn = duckdb.connect(str(settings.duckdb_path), read_only=True)
        try:
            yield conn
        finally:
            conn.close()


def query(settings: Settings, sql: str, params: list[Any] | None = None) -> list[dict[str, Any]]:
    with connect(settings) as conn:
        cur = conn.cursor()
        cur.execute(sql, params or [])
        cols = [d[0].lower() for d in cur.description]
        return [dict(zip(cols, row, strict=True)) for row in cur.fetchall()]
