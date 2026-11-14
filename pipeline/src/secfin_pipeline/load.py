"""Load the run's Parquet into the warehouse raw schema (SPEC 6.5).

DuckDB: raw.facts, raw.companies, raw.former_names, raw.filings in the DuckDB file. Idempotent per run_date:
one transaction deletes that run_date's rows and inserts the Parquet rows. `rebuild` recreates the raw tables
from every Parquet file in the lake (production on Fargate rebuilds the DuckDB file each run).
Snowflake: see load_snowflake (PUT to an internal stage, COPY INTO ... MATCH_BY_COLUMN_NAME).
"""

from __future__ import annotations

import datetime as dt
import logging
import os
from pathlib import Path
from typing import Any

import duckdb

from secfin_pipeline.flatten import SCHEMAS
from secfin_pipeline.storage import Lake, parquet_key

log = logging.getLogger("secfin.load")

TABLES = ("facts", "companies", "former_names", "filings")

_DUCK_TYPES = {
    "int32": "INTEGER",
    "string": "VARCHAR",
    "date32[day]": "DATE",
    "decimal128(38, 6)": "DECIMAL(38,6)",
    "list<item: string>": "VARCHAR[]",
}


def _ddl(table: str) -> str:
    cols = ", ".join(f'"{f.name}" {_DUCK_TYPES[str(f.type)]}' for f in SCHEMAS[table])
    return f"CREATE TABLE IF NOT EXISTS raw.{table} ({cols})"


def _sql_path(p: Path) -> str:
    return str(p).replace("'", "''")


def universe_rows(universe_csv: Path | None) -> list[tuple[int, str, str]]:
    """(cik, ticker, name) of the current universe; staging keeps only these companies (DECISIONS.md D-043)."""
    import csv

    from secfin_pipeline.settings import Settings

    path = universe_csv or Settings.from_env().universe_csv
    with Path(path).open() as f:
        return [(int(r["cik"]), r["ticker"], r["name"]) for r in csv.DictReader(f)]


def load_duckdb(db_path: Path, files: dict[str, list[tuple[dt.date, Path]]], rebuild: bool = False,
                universe_csv: Path | None = None) -> dict[str, int]:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path))
    try:
        con.execute("CREATE SCHEMA IF NOT EXISTS raw")
        counts = {}
        con.execute("BEGIN TRANSACTION")
        con.execute("CREATE OR REPLACE TABLE raw.universe (cik INTEGER, ticker VARCHAR, name VARCHAR)")
        con.executemany("INSERT INTO raw.universe VALUES (?, ?, ?)", universe_rows(universe_csv))
        con.execute("COMMIT")
        counts["universe"] = con.execute("SELECT count(*) FROM raw.universe").fetchone()[0]
        for table in TABLES:
            con.execute("BEGIN TRANSACTION")
            if rebuild:
                con.execute(f"DROP TABLE IF EXISTS raw.{table}")
            con.execute(_ddl(table))
            cols = ", ".join(f'"{n}"' for n in SCHEMAS[table].names)
            for run_date, path in sorted(files.get(table, [])):
                con.execute(f"DELETE FROM raw.{table} WHERE run_date = ?", [run_date])
                con.execute(f"INSERT INTO raw.{table} ({cols}) SELECT {cols} FROM read_parquet('{_sql_path(path)}')")
            con.execute("COMMIT")
            counts[table] = con.execute(f"SELECT count(*) FROM raw.{table}").fetchone()[0]
    finally:
        con.close()
    log.info("duckdb load done", extra={"db": str(db_path), "rows": counts})
    return counts


def run_files(lake: Lake, run_date: dt.date) -> dict[str, list[tuple[dt.date, Path]]]:
    out = {}
    for t in TABLES:
        key = parquet_key(t, run_date)
        lake.get(key)  # ensures the local mirror has it
        out[t] = [(run_date, lake.local_path(key))]
    return out


def all_files(lake: Lake) -> dict[str, list[tuple[dt.date, Path]]]:
    out: dict[str, list[tuple[dt.date, Path]]] = {t: [] for t in TABLES}
    for t in TABLES:
        for path in lake.sync_down(f"parquet/{t}/"):
            d = dt.date.fromisoformat(path.parent.name.split("=", 1)[1])
            out[t].append((d, path))
    return out


def fixture_files(fixture_dir: Path) -> dict[str, list[tuple[dt.date, Path]]]:
    import pyarrow.parquet as pq

    out = {}
    for t in TABLES:
        p = fixture_dir / f"{t}.parquet"
        dates = sorted(set(pq.read_table(p, columns=["run_date"]).column("run_date").to_pylist()))
        out[t] = [(dates[0], p)] if dates else []
    return out


# ---------------------------------------------------------------- Snowflake
def snowflake_connect() -> Any:
    """Key-pair auth for the service user. All values come from the environment (never logged)."""
    import snowflake.connector
    from cryptography.hazmat.primitives import serialization

    key_path = Path(os.environ["SNOWFLAKE_PRIVATE_KEY_PATH"])
    passphrase = os.environ.get("SNOWFLAKE_PRIVATE_KEY_PASSPHRASE")
    key = serialization.load_pem_private_key(
        key_path.read_bytes(), password=passphrase.encode() if passphrase else None
    )
    der = key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    return snowflake.connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        user=os.environ["SNOWFLAKE_USER"],
        private_key=der,
        role=os.environ.get("SNOWFLAKE_ROLE"),
        warehouse=os.environ.get("SNOWFLAKE_WAREHOUSE"),
        database=os.environ.get("SNOWFLAKE_DATABASE"),
        schema="RAW",
    )


_SF_TYPES = {
    "INTEGER": "NUMBER(10,0)",
    "VARCHAR": "VARCHAR",
    "DATE": "DATE",
    "DECIMAL(38,6)": "NUMBER(38,6)",
    "VARCHAR[]": "ARRAY",
}


def load_snowflake(files: dict[str, list[tuple[dt.date, Path]]], suspend: bool = True) -> dict[str, int]:
    """PUT each Parquet file to the table stage and COPY INTO raw.<table>, idempotent per run_date."""
    conn = snowflake_connect()
    counts = {}
    try:
        cur = conn.cursor()
        cur.execute("CREATE SCHEMA IF NOT EXISTS RAW")
        cur.execute("CREATE OR REPLACE TABLE RAW.UNIVERSE (CIK NUMBER(10,0), TICKER VARCHAR, NAME VARCHAR)")
        cur.executemany("INSERT INTO RAW.UNIVERSE (CIK, TICKER, NAME) VALUES (%s, %s, %s)", universe_rows(None))
        for table in TABLES:
            cols = ", ".join(f"{f.name.upper()} {_SF_TYPES[_DUCK_TYPES[str(f.type)]]}" for f in SCHEMAS[table])
            cur.execute(f"CREATE TABLE IF NOT EXISTS RAW.{table.upper()} ({cols})")
            for run_date, path in sorted(files.get(table, [])):
                stage = f"@%{table.upper()}/date={run_date.isoformat()}"
                cur.execute(f"PUT 'file://{path}' {stage} OVERWRITE = TRUE AUTO_COMPRESS = FALSE")
                cur.execute("BEGIN")
                cur.execute(f"DELETE FROM RAW.{table.upper()} WHERE RUN_DATE = %s", (run_date,))
                cur.execute(
                    f"COPY INTO RAW.{table.upper()} FROM {stage} FILE_FORMAT = (TYPE = PARQUET) "
                    "MATCH_BY_COLUMN_NAME = CASE_INSENSITIVE"
                )
                cur.execute("COMMIT")
            cur.execute(f"SELECT COUNT(*) FROM RAW.{table.upper()}")
            counts[table] = cur.fetchone()[0]
        if suspend and os.environ.get("SNOWFLAKE_WAREHOUSE"):
            cur.execute(f"ALTER WAREHOUSE {os.environ['SNOWFLAKE_WAREHOUSE']} SUSPEND")
    finally:
        conn.close()
    return counts
