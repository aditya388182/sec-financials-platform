"""The local-folder lake must behave like S3, and no step may carry an empty dataset forward (DECISIONS.md D-051)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from secfin_pipeline import load as ld
from secfin_pipeline import steps
from secfin_pipeline.checks import DataVolumeError, check_facts
from secfin_pipeline.flatten import FACTS_SCHEMA
from secfin_pipeline.freeze import freeze
from secfin_pipeline.storage import parquet_key
from secfin_pipeline.universe import read_csv

DAY = dt.date(2026, 1, 2)
TICKER_CIK = {"AAPL": 320193, "MSFT": 789019, "WMT": 104169, "META": 1326801, "TSN": 100493}  # as in conftest


def write_universe(settings) -> None:
    rows = "".join(f"{cik},{t},{t},Nasdaq,Revenues,1,CY2025\n" for t, cik in TICKER_CIK.items())
    settings.universe_csv.write_text("cik,ticker,name,exchange,revenue_tag,revenue_value,frame\n" + rows)
    assert len(read_csv(settings.universe_csv)) == len(TICKER_CIK)


def test_list_keys_matches_a_partial_file_name_like_s3(lake):
    for name in ("extract_0000", "extract_0001", "detect"):
        lake.put_json(f"manifests/date={DAY}/{name}.json", {})
    lake.put_json(f"manifests/date={DAY}x/extract_0000.json", {})
    assert lake.list_keys(f"manifests/date={DAY}/extract_") == [
        f"manifests/date={DAY}/extract_0000.json", f"manifests/date={DAY}/extract_0001.json"]
    assert lake.list_keys("nothing/here_") == []


def test_extract_then_flatten_in_a_local_lake_yields_facts(settings, lake, sec_mock):
    write_universe(settings)
    client = steps.make_client(settings)
    try:
        steps.step_detect(settings, DAY, backfill=True, lake=lake, client=client, state={})
        steps.step_extract(settings, DAY, sorted(TICKER_CIK.values()), 0, lake=lake, client=client, state={},
                           force=True)
    finally:
        client.close()
    summary = steps.step_flatten(settings, DAY, lake=lake)
    assert summary["companyfacts_flattened"] == 5
    assert summary["fact_rows"] > 10_000


def test_flatten_stops_when_changed_companies_have_no_extraction(settings, lake, sec_mock):
    write_universe(settings)
    client = steps.make_client(settings)
    try:
        steps.step_detect(settings, DAY, backfill=True, lake=lake, client=client, state={})
    finally:
        client.close()
    with pytest.raises(DataVolumeError, match="no extraction record"):
        steps.step_flatten(settings, DAY, lake=lake)
    assert not lake.exists(parquet_key("facts", DAY))


def test_volume_limits():
    with pytest.raises(DataVolumeError, match="0 facts"):
        check_facts(1, 0, 0, "x")
    with pytest.raises(DataVolumeError, match="far fewer"):
        check_facts(500, 500, 20_000, "x")  # 40 rows per company
    with pytest.raises(DataVolumeError, match="far fewer"):
        check_facts(500, 100, 1_000_000, "x")  # most companies empty
    check_facts(500, 481, 1_150_000, "x")
    check_facts(0, 0, 0, "x")  # nothing was expected


def test_empty_facts_are_never_frozen_or_loaded(settings, lake, tmp_path):
    fixtures = Path(__file__).resolve().parents[2] / "data" / "fixtures"
    for t in ld.TABLES:
        lake.put(parquet_key(t, DAY), (fixtures / f"{t}.parquet").read_bytes())
    empty = tmp_path / "empty.parquet"
    pq.write_table(FACTS_SCHEMA.empty_table(), empty)
    lake.put(parquet_key("facts", DAY), empty.read_bytes())
    write_universe(settings)
    with pytest.raises(DataVolumeError, match="0 facts"):
        freeze(lake, DAY, settings.universe_csv, tmp_path / "frozen")
    assert not (tmp_path / "frozen").exists()
    files = {t: [(DAY, lake.local_path(parquet_key(t, DAY)))] for t in ld.TABLES}
    with pytest.raises(DataVolumeError, match="refusing to replace"):
        ld.load_duckdb(tmp_path / "w.duckdb", files, rebuild=True, universe_csv=settings.universe_csv)
    assert not (tmp_path / "w.duckdb").exists()
