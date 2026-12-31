"""Atomic publish from the warehouse marts to Postgres serving tables (SPEC 7.2).

1. Drop leftovers (serving.*__new / *__old) from a killed run.
2. For each table T: CREATE TABLE serving.T__new (LIKE serving.T INCLUDING ALL); COPY the mart rows in (CSV stream).
3. Verify row count and checksums (count plus sums of numeric columns) against the warehouse; abort on any mismatch.
4. One transaction: lock every serving table up front (ACCESS EXCLUSIVE) with a short lock_timeout, rename every
   T -> T__old and T__new -> T, drop every T__old, give the new indexes the original (Flyway) names, insert the
   publish_log row, commit. Readers therefore see the old tables or the new ones, never a mix.
   The lock timeout (200 ms) is shorter than Postgres's deadlock_timeout (1 s): when a reader that touches several
   tables forms a lock cycle with the swap, the swap gives up and rolls back before any reader's deadlock check runs,
   so readers never fail; the swap retries with jitter (DECISIONS.md D-022, found by the concurrent-read test).

Test hooks (proof tests only): PUBLISH_PAUSE_BEFORE_SWAP=<s> sleeps after verification, PUBLISH_PAUSE_IN_SWAP=<s> sleeps
inside the swap transaction; PUBLISH_PAUSE_MARKER=<path> is written when a pause starts.
"""

from __future__ import annotations

import json
import logging
import os
import random
import re
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql

from secfin_pipeline import warehouse
from secfin_pipeline.digest import rows_digest
from secfin_pipeline.results import git_info
from secfin_pipeline.settings import Settings

log = logging.getLogger("secfin.publish")


@dataclass(frozen=True)
class TableSpec:
    name: str  # serving table
    source: str  # warehouse relation
    columns: tuple[str, ...]
    numeric: tuple[str, ...]  # summed for the checksum
    where: str = ""


TABLES: tuple[TableSpec, ...] = (
    TableSpec("companies", "marts.mart_companies",
              ("cik", "ticker", "name", "exchange", "sic", "sic_description", "sic2", "fiscal_year_end",
               "first_period_end", "last_period_end", "last_filed", "values_count", "coverage_pct"),
              ("cik", "values_count", "coverage_pct")),
    TableSpec("company_names", "marts.dim_company",
              ("company_sk", "cik", "name", "valid_from", "valid_to", "is_current", "source"), ("cik",)),
    TableSpec("metrics", "marts.dim_metric",
              ("metric", "label", "unit", "period_type", "additive", "description", "sort_order"), ("sort_order",)),
    TableSpec("financials", "marts.fct_financials",
              ("cik", "metric", "period_type", "fiscal_year", "fiscal_year_end_date", "fiscal_quarter", "fiscal_label",
               "period_start", "period_end", "value", "accn", "form", "filed", "tag_used", "derived", "derivation",
               "restated", "first_reported_value", "first_filed", "version_count"),
              ("cik", "fiscal_year", "value", "first_reported_value", "version_count")),
    TableSpec("financials_history", "marts.fct_financials_history",
              ("cik", "metric", "period_type", "fiscal_year", "fiscal_year_end_date", "fiscal_quarter", "fiscal_label",
               "period_start", "period_end", "reported_period_end", "value", "accn", "form", "filed", "tag_used",
               "derived", "derivation"),
              ("cik", "fiscal_year", "value")),
    TableSpec("company_quarterly", "marts.mart_company_quarterly",
              ("cik", "fiscal_year", "fiscal_quarter", "fiscal_label", "period_end", "calendar_year",
               "calendar_quarter",
               "sic2", "revenue", "cost_of_revenue", "gross_profit", "operating_income", "net_income", "eps_diluted",
               "total_assets", "total_liabilities", "stockholders_equity", "liabilities_and_equity", "cash",
               "operating_cash_flow", "gross_margin", "operating_margin", "net_margin", "revenue_yoy", "revenue_qoq",
               "revenue_rank_in_sic2", "companies_in_sic2_quarter"),
              ("cik", "revenue", "net_income", "total_assets", "gross_margin", "revenue_yoy")),
    TableSpec("latest_annual", "marts.mart_latest_annual",
              ("cik", "metric", "fiscal_year", "fiscal_label", "period_end", "value", "derived", "accn", "filed",
               "ticker", "name", "sic2"),
              ("cik", "value")),
    TableSpec("coverage", "marts.mart_coverage",
              ("cik", "ticker", "name", "metric", "quarters_present", "quarters_expected", "coverage_pct",
               "derived_quarters", "distinct_tags", "tag_switched", "tags_used", "window_start_idx", "window_end_idx"),
              ("cik", "quarters_present", "coverage_pct", "derived_quarters")),
)


LOCK_TIMEOUT_MS = 200  # must stay below the server's deadlock_timeout (default 1 s)


class PublishVerificationError(RuntimeError):
    pass


def checksum_sql(spec: TableSpec, relation: str) -> str:
    sums = ", ".join(f"coalesce(sum({c}), 0) as sum_{c}" for c in spec.numeric)
    return f"select count(*) as row_count, {sums} from {relation}"


def _norm(v: Any) -> str:
    d = Decimal(str(v))
    return format(d.normalize(), "f") if d != 0 else "0"


# ---------------------------------------------------------------- warehouse side
class WarehouseSource:
    """Reads mart rows and checksums. DuckDB exports CSV natively; Snowflake and BigQuery stream rows."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @contextmanager
    def open(self) -> Iterator[WarehouseSource]:
        with warehouse.connect(self.settings) as self._conn:
            yield self

    def checksum(self, spec: TableSpec) -> dict[str, str]:
        cur = self._conn.cursor()
        cur.execute(checksum_sql(spec, spec.source))
        cols = [d[0].lower() for d in cur.description]
        return {c: _norm(v) for c, v in zip(cols, cur.fetchone(), strict=True)}

    def row_digest(self, spec: TableSpec) -> str:
        cur = self._conn.cursor()
        cur.execute(f"select {', '.join(spec.columns)} from {spec.source}")
        return rows_digest(row for batch in iter(lambda: cur.fetchmany(20_000), []) for row in batch)[1]

    def write_csv(self, spec: TableSpec, path: Path) -> None:
        cols = ", ".join(spec.columns)
        if self.settings.warehouse != "duckdb":
            import csv

            cur = self._conn.cursor()
            cur.execute(f"select {cols} from {spec.source}")
            with path.open("w", newline="") as f:
                w = csv.writer(f)
                for row in iter(cur.fetchone, None):
                    w.writerow(["" if v is None else v for v in row])
            return
        target = str(path).replace("'", "''")
        self._conn.execute(f"COPY (select {cols} from {spec.source}) TO '{target}' (FORMAT csv, HEADER false)")


# ---------------------------------------------------------------- Postgres side
def _ident(*parts: str) -> sql.Composed:
    return sql.SQL(".").join(sql.Identifier(p) for p in parts)


def cleanup_leftovers(conn: psycopg.Connection) -> list[str]:
    rows = conn.execute(
        "select tablename from pg_tables where schemaname = 'serving' and (tablename like '%\\_\\_new' "
        "or tablename like '%\\_\\_old')"
    ).fetchall()
    for (t,) in rows:
        conn.execute(sql.SQL("DROP TABLE IF EXISTS {}").format(_ident("serving", t)))
    conn.commit()
    if rows:
        log.warning("dropped leftover tables from an interrupted publish", extra={"tables": [r[0] for r in rows]})
    return [r[0] for r in rows]


def _pause(env: str) -> None:
    seconds = float(os.environ.get(env, "0") or 0)
    if seconds <= 0:
        return
    marker = os.environ.get("PUBLISH_PAUSE_MARKER")
    if marker:
        Path(marker).write_text(f"{env} {os.getpid()}\n")
    log.warning("test hook pause", extra={"hook": env, "seconds": seconds})
    time.sleep(seconds)


def _index_defs(conn: psycopg.Connection, table: str) -> dict[str, str]:
    rows = conn.execute(
        "select indexname, indexdef from pg_indexes where schemaname = 'serving' and tablename = %s", (table,)
    ).fetchall()
    return {re.sub(r"INDEX \S+ ON ", "INDEX ON ", d).replace(f"serving.{table}__new ", f"serving.{table} "): n
            for n, d in rows}


def _swap(conn: psycopg.Connection, run_id: str, counts: dict[str, int], checksums: dict[str, Any],
          dbt_summary: dict | None, coverage_summary: dict | None, target: str) -> int:
    with conn.transaction():
        conn.execute(sql.SQL("SET LOCAL lock_timeout = {}").format(sql.Literal(f"{LOCK_TIMEOUT_MS}ms")))
        conn.execute(sql.SQL("LOCK TABLE {} IN ACCESS EXCLUSIVE MODE").format(
            sql.SQL(", ").join(_ident("serving", s.name) for s in TABLES)))
        original = {s.name: _index_defs(conn, s.name) for s in TABLES}
        for s in TABLES:
            conn.execute(sql.SQL("ALTER TABLE {} RENAME TO {}").format(_ident("serving", s.name),
                                                                       sql.Identifier(f"{s.name}__old")))
            conn.execute(sql.SQL("ALTER TABLE {} RENAME TO {}").format(_ident("serving", f"{s.name}__new"),
                                                                       sql.Identifier(s.name)))
        _pause("PUBLISH_PAUSE_IN_SWAP")
        for s in TABLES:
            conn.execute(sql.SQL("DROP TABLE {}").format(_ident("serving", f"{s.name}__old")))
            # Restore the Flyway index names so names never accumulate across publishes.
            for norm_def, new_name in _index_defs(conn, s.name).items():
                old_name = original[s.name].get(norm_def)
                if old_name and old_name != new_name:
                    conn.execute(sql.SQL("ALTER INDEX {} RENAME TO {}").format(_ident("serving", new_name),
                                                                               sql.Identifier(old_name)))
        commit, _ = git_info()
        row = conn.execute(
            """insert into serving.publish_log
                 (run_id, row_counts, checksums, dbt_summary, coverage_summary, warehouse_target, git_commit)
               values (%s, %s, %s, %s, %s, %s, %s) returning publish_id""",
            (run_id, json.dumps(counts), json.dumps(checksums), json.dumps(dbt_summary, default=str),
             json.dumps(coverage_summary, default=str), target, commit),
        ).fetchone()
    return int(row[0])


def publish(settings: Settings, run_id: str, dbt_summary: dict | None = None,
            coverage_summary: dict | None = None, max_lock_retries: int = 50) -> dict[str, Any]:
    t0 = time.perf_counter()
    timings: dict[str, float] = {}
    source = WarehouseSource(settings)
    with psycopg.connect(settings.postgres_dsn) as conn, source.open(), tempfile.TemporaryDirectory() as tmp:
        dropped = cleanup_leftovers(conn)
        expected: dict[str, dict[str, str]] = {}
        for spec in TABLES:
            ts = time.perf_counter()
            expected[spec.name] = source.checksum(spec)
            csv_path = Path(tmp) / f"{spec.name}.csv"
            source.write_csv(spec, csv_path)
            new = _ident("serving", f"{spec.name}__new")
            conn.execute(sql.SQL("CREATE TABLE {} (LIKE {} INCLUDING ALL)").format(new, _ident("serving", spec.name)))
            cols = sql.SQL(", ").join(sql.Identifier(c) for c in spec.columns)
            with conn.cursor().copy(sql.SQL("COPY {} ({}) FROM STDIN WITH (FORMAT csv)").format(new, cols)) as cp, \
                    csv_path.open("rb") as f:
                while chunk := f.read(1 << 20):
                    cp.write(chunk)
            conn.commit()
            timings[f"copy_{spec.name}"] = round(time.perf_counter() - ts, 3)
        # verify everything before touching the live tables
        actual = {}
        for spec in TABLES:
            row = conn.execute(checksum_sql(spec, f"serving.{spec.name}__new")).fetchone()
            cols = ["row_count", *[f"sum_{c}" for c in spec.numeric]]
            actual[spec.name] = {c: _norm(v) for c, v in zip(cols, row, strict=True)}
            if actual[spec.name] != expected[spec.name]:
                raise PublishVerificationError(
                    f"{spec.name}: warehouse {expected[spec.name]} != postgres {actual[spec.name]}; swap aborted")
        conn.commit()
        _pause("PUBLISH_PAUSE_BEFORE_SWAP")
        counts = {k: int(v["row_count"]) for k, v in actual.items()}
        target = settings.warehouse
        lock_retries = 0
        for attempt in range(1, max_lock_retries + 1):
            ts = time.perf_counter()
            try:
                publish_id = _swap(conn, run_id, counts, actual, dbt_summary, coverage_summary, target)
                timings["swap"] = round(time.perf_counter() - ts, 3)
                break
            except (psycopg.errors.LockNotAvailable, psycopg.errors.DeadlockDetected) as exc:
                lock_retries += 1
                log.warning("swap lock not acquired, rolled back and retrying",
                            extra={"attempt": attempt, "error": type(exc).__name__})
                if attempt == max_lock_retries:
                    raise
                time.sleep(random.uniform(0.05, 0.25))
    result = {"publish_id": publish_id, "row_counts": counts, "checksums": actual, "dropped_leftovers": dropped,
              "timings": timings, "swap_lock_retries": lock_retries, "seconds": round(time.perf_counter() - t0, 3)}
    log.info("publish done", extra={"publish_id": publish_id, "rows": counts})
    return result


def current_version(dsn: str) -> int | None:
    with psycopg.connect(dsn) as conn:
        row = conn.execute("select max(publish_id) from serving.publish_log").fetchone()
    return int(row[0]) if row and row[0] is not None else None
