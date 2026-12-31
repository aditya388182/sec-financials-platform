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

from secfin_pipeline.checks import require_facts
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


# raw.input_manifest names the exact input a warehouse was loaded from; adapter_diff refuses to compare different ones.
NOT_FROZEN = "not-frozen"


def universe_rows(universe_csv: Path | None) -> list[tuple[int, str, str]]:
    """(cik, ticker, name) of the current universe; staging keeps only these companies (DECISIONS.md D-043)."""
    import csv

    from secfin_pipeline.settings import Settings

    path = universe_csv or Settings.from_env().universe_csv
    with Path(path).open() as f:
        return [(int(r["cik"]), r["ticker"], r["name"]) for r in csv.DictReader(f)]


def load_duckdb(db_path: Path, files: dict[str, list[tuple[dt.date, Path]]], rebuild: bool = False,
                universe_csv: Path | None = None, input_sha256: str = NOT_FROZEN) -> dict[str, int]:
    if rebuild:
        require_facts([p for _, p in files.get("facts", [])])
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path))
    try:
        con.execute("CREATE SCHEMA IF NOT EXISTS raw")
        counts = {}
        con.execute("BEGIN TRANSACTION")
        con.execute("CREATE OR REPLACE TABLE raw.universe (cik INTEGER, ticker VARCHAR, name VARCHAR)")
        con.executemany("INSERT INTO raw.universe VALUES (?, ?, ?)", universe_rows(universe_csv))
        con.execute("CREATE OR REPLACE TABLE raw.input_manifest (input_sha256 VARCHAR)")
        con.execute("INSERT INTO raw.input_manifest VALUES (?)", [input_sha256])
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


def load_snowflake(files: dict[str, list[tuple[dt.date, Path]]], suspend: bool = True, rebuild: bool = False,
                   universe_csv: Path | None = None, input_sha256: str = NOT_FROZEN) -> dict[str, int]:
    """PUT each Parquet file to the table stage and COPY INTO raw.<table>, idempotent per run_date.

    Column names are quoted upper-case: START is a reserved word. FORCE reloads a file Snowflake has loaded before
    (without it, the DELETE would be followed by a COPY that skips the file and leaves the date empty).
    """
    if rebuild:
        require_facts([p for _, p in files.get("facts", [])])
    conn = snowflake_connect()
    counts = {}
    try:
        cur = conn.cursor()
        cur.execute("CREATE SCHEMA IF NOT EXISTS RAW")
        cur.execute("CREATE OR REPLACE TABLE RAW.UNIVERSE (CIK NUMBER(10,0), TICKER VARCHAR, NAME VARCHAR)")
        cur.executemany("INSERT INTO RAW.UNIVERSE (CIK, TICKER, NAME) VALUES (%s, %s, %s)", universe_rows(universe_csv))
        cur.execute("CREATE OR REPLACE TABLE RAW.INPUT_MANIFEST (INPUT_SHA256 VARCHAR)")
        cur.execute("INSERT INTO RAW.INPUT_MANIFEST VALUES (%s)", (input_sha256,))
        for table in TABLES:
            create = "CREATE OR REPLACE TABLE" if rebuild else "CREATE TABLE IF NOT EXISTS"
            cur.execute(f"{create} RAW.{table.upper()} ({snowflake_columns(table)})")
            for run_date, path in sorted(files.get(table, [])):
                stage = f"@%{table.upper()}/date={run_date.isoformat()}/"
                cur.execute(f"REMOVE {stage}")
                cur.execute(f"PUT 'file://{path}' {stage} OVERWRITE = TRUE AUTO_COMPRESS = FALSE")
                cur.execute("BEGIN")
                cur.execute(f"DELETE FROM RAW.{table.upper()} WHERE RUN_DATE = %s", (run_date,))
                cur.execute(snowflake_copy(table, stage))
                cur.execute("COMMIT")
            cur.execute(f"SELECT COUNT(*) FROM RAW.{table.upper()}")
            counts[table] = cur.fetchone()[0]
        if suspend and os.environ.get("SNOWFLAKE_WAREHOUSE"):
            suspend_warehouse(cur, os.environ["SNOWFLAKE_WAREHOUSE"])
    finally:
        conn.close()
    return counts


def snowflake_columns(table: str) -> str:
    return ", ".join(f'"{f.name.upper()}" {_SF_TYPES[_DUCK_TYPES[str(f.type)]]}' for f in SCHEMAS[table])


def snowflake_copy(table: str, stage: str) -> str:
    # The vectorized scanner always honours Parquet logical types (dates, decimals).
    return (
        f"COPY INTO RAW.{table.upper()} FROM {stage} "
        "FILE_FORMAT = (TYPE = PARQUET USE_VECTORIZED_SCANNER = TRUE) "
        "MATCH_BY_COLUMN_NAME = CASE_INSENSITIVE FORCE = TRUE PURGE = TRUE"
    )


def suspend_warehouse(cur: Any, warehouse: str) -> None:
    """Best effort: suspending an already suspended warehouse is an error, and auto-suspend covers us anyway."""
    try:
        cur.execute(f"ALTER WAREHOUSE {warehouse} SUSPEND")
    except Exception as exc:
        log.warning("warehouse suspend skipped", extra={"error": type(exc).__name__})


# ---------------------------------------------------------------- BigQuery
def bigquery_client() -> Any:
    """Application-default credentials (`gcloud auth application-default login`); no key file."""
    from google.cloud import bigquery

    return bigquery.Client(project=os.environ["BIGQUERY_PROJECT"],
                           location=os.environ.get("BIGQUERY_LOCATION") or "US")


def bigquery_schema(table: str) -> list[Any]:
    from google.cloud import bigquery

    types = {"INTEGER": "INT64", "VARCHAR": "STRING", "DATE": "DATE", "DECIMAL(38,6)": "NUMERIC"}
    out = []
    for f in SCHEMAS[table]:
        duck = _DUCK_TYPES[str(f.type)]
        repeated = duck == "VARCHAR[]"
        out.append(bigquery.SchemaField(f.name, "STRING" if repeated else types[duck],
                                        mode="REPEATED" if repeated else "NULLABLE"))
    return out


def load_bigquery(files: dict[str, list[tuple[dt.date, Path]]], universe_csv: Path | None = None,
                  input_sha256: str = NOT_FROZEN, client: Any | None = None) -> dict[str, int]:
    """Replace raw.<table> with the given files using load jobs only. The sandbox has no DML, so there is no
    per-run_date DELETE: every load rebuilds the raw tables."""
    from google.cloud import bigquery

    require_facts([p for _, p in files.get("facts", [])])  # this loader always replaces the tables
    client = client or bigquery_client()
    client.create_dataset(f"{client.project}.raw", exists_ok=True)
    replace = bigquery.WriteDisposition.WRITE_TRUNCATE

    def load_rows(table: str, schema: list[Any], rows: list[dict[str, Any]]) -> None:
        config = bigquery.LoadJobConfig(schema=schema, write_disposition=replace)
        client.load_table_from_json(rows, f"{client.project}.raw.{table}", job_config=config).result()

    load_rows("universe", [bigquery.SchemaField("cik", "INT64"), bigquery.SchemaField("ticker", "STRING"),
                           bigquery.SchemaField("name", "STRING")],
              [{"cik": c, "ticker": t, "name": n} for c, t, n in universe_rows(universe_csv)])
    load_rows("input_manifest", [bigquery.SchemaField("input_sha256", "STRING")], [{"input_sha256": input_sha256}])
    counts = {}
    for table in TABLES:
        dest = f"{client.project}.raw.{table}"
        if not files.get(table):
            client.delete_table(dest, not_found_ok=True)
            client.create_table(bigquery.Table(dest, schema=bigquery_schema(table)))
        for i, (_, path) in enumerate(sorted(files.get(table, []))):
            config = bigquery.LoadJobConfig(
                source_format=bigquery.SourceFormat.PARQUET,
                schema=bigquery_schema(table),
                write_disposition=replace if i == 0 else bigquery.WriteDisposition.WRITE_APPEND,
                decimal_target_types=["NUMERIC"],
            )
            options = bigquery.ParquetOptions()
            options.enable_list_inference = True  # tickers, exchanges
            config.parquet_options = options
            with path.open("rb") as f:
                client.load_table_from_file(f, dest, job_config=config).result()
        counts[table] = client.get_table(dest).num_rows
    log.info("bigquery load done", extra={"rows": counts})
    return counts
