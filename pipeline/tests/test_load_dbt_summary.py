from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from secfin_pipeline.dbt_runner import summarize
from secfin_pipeline.flatten import SCHEMAS
from secfin_pipeline.load import fixture_files, load_duckdb

FIXTURE_DIR = Path(__file__).resolve().parents[2] / "data" / "fixtures"


def _facts_file(tmp: Path, run_date: dt.date, n: int) -> Path:
    rows = [{"cik": 1, "taxonomy": "us-gaap", "tag": "Assets", "unit": "USD", "start": None,
             "end": dt.date(2024, 12, 31), "val": None, "accn": f"a{i}", "fy": 2024, "fp": "FY", "form": "10-K",
             "filed": dt.date(2025, 2, 1), "frame": None, "source_sha256": "x", "run_date": run_date} for i in range(n)]
    path = tmp / f"facts_{run_date}.parquet"
    pq.write_table(pa.Table.from_pylist(rows, schema=SCHEMAS["facts"]), path)
    return path


def test_load_is_idempotent_per_run_date(tmp_path):
    db = tmp_path / "w.duckdb"
    d1, d2 = dt.date(2026, 1, 1), dt.date(2026, 1, 2)
    f1 = _facts_file(tmp_path, d1, 3)
    assert load_duckdb(db, {"facts": [(d1, f1)]})["facts"] == 3
    assert load_duckdb(db, {"facts": [(d1, f1)]})["facts"] == 3  # rerun replaces, never duplicates
    f2 = _facts_file(tmp_path, d2, 2)
    assert load_duckdb(db, {"facts": [(d2, f2)]})["facts"] == 5
    con = duckdb.connect(str(db))
    assert con.execute("select run_date, count(*) from raw.facts group by 1 order by 1").fetchall() == [(d1, 3), (d2, 2)]


def test_fixture_loads_exact_decimals(tmp_path):
    db = tmp_path / "f.duckdb"
    counts = load_duckdb(db, fixture_files(FIXTURE_DIR), rebuild=True)
    assert counts["companies"] == 5 and counts["facts"] > 10_000
    con = duckdb.connect(str(db))
    assert con.execute("select typeof(val) from raw.facts limit 1").fetchone()[0] == "DECIMAL(38,6)"


def test_dbt_summary_counts_by_status(tmp_path):
    rr = {"metadata": {"dbt_version": "1.12.6"}, "elapsed_time": 3.21, "results": [
        {"unique_id": "model.secfin.a", "status": "success"},
        {"unique_id": "test.secfin.t1", "status": "pass"},
        {"unique_id": "test.secfin.t2", "status": "warn", "failures": 4},
        {"unique_id": "unit_test.secfin.a.u", "status": "pass"},
        {"unique_id": "snapshot.secfin.s", "status": "success"},
    ]}
    p = tmp_path / "run_results.json"
    p.write_text(json.dumps(rr))
    s = summarize(p, "ci")
    assert s["tests"] == {"pass": 1, "warn": 1, "fail": 0, "error": 0, "skipped": 0}
    assert s["unit_tests_total"] == 1 and s["models_total"] == 1
    assert s["not_passing"] == [{"node": "test.secfin.t2", "status": "warn", "failures": 4}]
