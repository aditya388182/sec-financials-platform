"""pipeline.filing_state and pipeline.runs access (tables owned by Flyway)."""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import psycopg


@dataclass(frozen=True)
class FilingState:
    cik: int
    last_accession: str | None
    last_filed: dt.date | None
    companyfacts_sha256: str | None


def connect(dsn: str) -> psycopg.Connection:
    return psycopg.connect(dsn, autocommit=False)


def load_state(dsn: str) -> dict[int, FilingState]:
    with connect(dsn) as conn:
        rows = conn.execute(
            "SELECT cik, last_accession, last_filed, companyfacts_sha256 FROM pipeline.filing_state"
        ).fetchall()
    return {r[0]: FilingState(r[0], r[1], r[2], r[3].strip() if r[3] else None) for r in rows}


def upsert_state(dsn: str, states: Iterable[FilingState]) -> int:
    rows = [(s.cik, s.last_accession, s.last_filed, s.companyfacts_sha256) for s in states]
    if not rows:
        return 0
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO pipeline.filing_state (cik, last_accession, last_filed, companyfacts_sha256, updated_at)
            VALUES (%s, %s, %s, %s, now())
            ON CONFLICT (cik) DO UPDATE SET
              last_accession = EXCLUDED.last_accession,
              last_filed = EXCLUDED.last_filed,
              companyfacts_sha256 = COALESCE(EXCLUDED.companyfacts_sha256, pipeline.filing_state.companyfacts_sha256),
              updated_at = now()
            """,
            rows,
        )
        conn.commit()
    return len(rows)


def start_run(dsn: str, run_id: str, logical_date: dt.date, mode: str, warehouse: str) -> None:
    with connect(dsn) as conn:
        conn.execute(
            """
            INSERT INTO pipeline.runs (run_id, logical_date, mode, warehouse, status, started_at)
            VALUES (%s, %s, %s, %s, 'running', now())
            ON CONFLICT (run_id) DO UPDATE SET status = 'running', started_at = now(), finished_at = NULL,
              error = NULL, mode = EXCLUDED.mode, warehouse = EXCLUDED.warehouse
            """,
            (run_id, logical_date, mode, warehouse),
        )
        conn.commit()


def ensure_run(dsn: str, run_id: str, logical_date: dt.date, mode: str, warehouse: str) -> None:
    """Create the run row if it does not exist yet (a task can fail before detect_new_filings starts the run)."""
    with connect(dsn) as conn:
        conn.execute(
            """
            INSERT INTO pipeline.runs (run_id, logical_date, mode, warehouse, status, started_at)
            VALUES (%s, %s, %s, %s, 'running', now())
            ON CONFLICT (run_id) DO NOTHING
            """,
            (run_id, logical_date, mode, warehouse),
        )
        conn.commit()


def finish_run(dsn: str, run_id: str, status: str, **fields: Any) -> None:
    allowed = {"task_timings", "changed_ciks", "requests", "retries", "http_429", "row_counts", "dbt_summary",
               "publish_id", "error"}
    sets = ["status = %s", "finished_at = now()"]
    vals: list[Any] = [status]
    for k, v in fields.items():
        if k not in allowed:
            raise ValueError(f"unknown run field {k}")
        if k in {"task_timings", "row_counts", "dbt_summary"} and v is not None:
            v = json.dumps(v, default=str)
        sets.append(f"{k} = %s")
        vals.append(v)
    vals.append(run_id)
    with connect(dsn) as conn:
        conn.execute(f"UPDATE pipeline.runs SET {', '.join(sets)} WHERE run_id = %s", vals)
        conn.commit()


def merge_task_timing(dsn: str, run_id: str, task: str, seconds: float, status: str) -> None:
    patch = json.dumps({task: {"seconds": round(seconds, 3), "status": status}})
    with connect(dsn) as conn:
        conn.execute(
            "UPDATE pipeline.runs SET task_timings = task_timings || %s::jsonb WHERE run_id = %s",
            (patch, run_id),
        )
        conn.commit()
