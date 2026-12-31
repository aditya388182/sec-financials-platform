"""What can be checked without a Snowflake or Google account: the frozen input, the row digest, the statements the
Snowflake loader sends and the load jobs the BigQuery loader configures. None of this proves a warehouse works."""

from __future__ import annotations

import datetime as dt
import json
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from secfin_pipeline import load as ld
from secfin_pipeline.digest import canonical, compare, rows_digest
from secfin_pipeline.freeze import FrozenInputError, freeze, frozen_files, verify
from secfin_pipeline.settings import Settings
from secfin_pipeline.storage import Lake, parquet_key

FIXTURE_DIR = Path(__file__).resolve().parents[2] / "data" / "fixtures"
DAY = dt.date(2026, 1, 2)


def _frozen(tmp_path: Path) -> Path:
    lake = Lake(Settings(local_data_dir=tmp_path / "lake", lake_backend="local"))
    assert lake.use_s3 is False
    for t in ld.TABLES:
        lake.put(parquet_key(t, DAY), (FIXTURE_DIR / f"{t}.parquet").read_bytes())
    universe = tmp_path / "universe.csv"
    universe.write_text("cik,ticker,name\n320193,AAPL,Apple Inc.\n")
    return freeze(lake, DAY, universe, tmp_path / "frozen")


def test_frozen_input_is_verified_and_never_overwritten(tmp_path):
    out = _frozen(tmp_path)
    doc = verify(out)
    assert doc["files"]["facts.parquet"]["rows"] > 0
    assert len(doc["input_sha256"]) == 64
    assert frozen_files(out, doc["run_date"])["facts"][0][0] == DAY
    with pytest.raises(FrozenInputError, match="already frozen"):
        _frozen(tmp_path)
    with (out / "universe.csv").open("a") as f:
        f.write("1,X,X\n")
    with pytest.raises(FrozenInputError, match="sha256"):
        verify(out)


def test_row_digest_ignores_order_and_type_but_not_values():
    a = [(1, Decimal("2.500000"), None, True, DAY), (2, Decimal(0), "x", False, None)]
    b = [(2, 0.0, "x", False, None), (1, 2.5, None, True, DAY)]
    assert rows_digest(a) == rows_digest(b)
    swapped = [(1, Decimal(0), None, True, DAY), (2, Decimal("2.5"), "x", False, None)]
    assert rows_digest(a)[1] != rows_digest(swapped)[1]  # same row count and sums, different rows
    assert rows_digest([*a, a[0]]) != rows_digest(a)
    assert rows_digest([("ab", "c")]) != rows_digest([("a", "bc")])
    assert canonical(None) != canonical("")


def test_compare_reports_each_pair():
    same = {"marts.x": {"row_count": "1", "row_digest": "aa"}}
    other = {"marts.x": {"row_count": "1", "row_digest": "bb"}}
    pairs = compare({"duckdb": same, "bigquery": same, "snowflake": other})
    assert pairs["duckdb_vs_bigquery"]["exact_match"] is True
    assert pairs["duckdb_vs_snowflake"]["marts"][0]["differences"] == {
        "row_digest": {"duckdb": "aa", "snowflake": "bb"}}


def test_snowflake_loader_statements(monkeypatch, tmp_path):
    sent: list[str] = []

    class Cursor:
        def execute(self, sql, params=None):
            sent.append(sql)

        def executemany(self, sql, rows):
            sent.append(sql)

        def fetchone(self):
            return (0,)

    monkeypatch.setattr(ld, "snowflake_connect", lambda: SimpleNamespace(cursor=Cursor, close=lambda: None))
    monkeypatch.delenv("SNOWFLAKE_WAREHOUSE", raising=False)
    out = _frozen(tmp_path)
    ld.load_snowflake(frozen_files(out, DAY.isoformat()), rebuild=True, universe_csv=out / "universe.csv",
                      input_sha256="abc")
    create = next(s for s in sent if "TABLE RAW.FACTS" in s)
    assert create.startswith("CREATE OR REPLACE TABLE") and '"START" DATE' in create  # START is reserved
    copy = next(s for s in sent if s.startswith("COPY INTO RAW.FACTS"))
    assert "FORCE = TRUE" in copy and "MATCH_BY_COLUMN_NAME" in copy


def test_bigquery_loader_uses_load_jobs_only(tmp_path):
    pytest.importorskip("google.cloud.bigquery")
    jobs: list[tuple[str, object]] = []
    done = SimpleNamespace(result=lambda: None)

    class Client:
        project = "p"

        def create_dataset(self, *a, **k):
            pass

        def load_table_from_json(self, rows, dest, job_config):
            jobs.append((dest, job_config))
            return done

        def load_table_from_file(self, f, dest, job_config):
            jobs.append((dest, job_config))
            return done

        def get_table(self, dest):
            return SimpleNamespace(num_rows=1)

        def query(self, *a, **k):
            raise AssertionError("the sandbox has no DML; loading must not run queries")

    out = _frozen(tmp_path)
    ld.load_bigquery(frozen_files(out, DAY.isoformat()), universe_csv=out / "universe.csv", client=Client())
    by_dest = dict(jobs)
    assert set(by_dest) == {f"p.raw.{t}" for t in (*ld.TABLES, "universe", "input_manifest")}
    assert all(c.write_disposition == "WRITE_TRUNCATE" for c in by_dest.values())
    facts = {f.name: f.field_type for f in by_dest["p.raw.facts"].schema}
    assert facts["val"] == "NUMERIC" and facts["end"] == "DATE"
    assert by_dest["p.raw.companies"].parquet_options.enable_list_inference is True
    assert {f.mode for f in by_dest["p.raw.companies"].schema if f.name == "tickers"} == {"REPEATED"}
    assert json.dumps(by_dest["p.raw.facts"].to_api_repr())  # the job config serializes
