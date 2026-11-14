"""Build the committed fixtures from a real run's archive (no new SEC requests):

- data/fixtures/<table>.parquet: the five probe companies' rows from that run's Parquet (CI, dbt, `make dev`)
- pipeline/fixtures/sec/: recorded SEC responses (gzipped JSON) for respx-based tests

Run: make fixture DATE=<run date of a backfill>
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import shutil
from pathlib import Path

import pyarrow.compute as pc
import pyarrow.parquet as pq

from secfin_pipeline.settings import Settings
from secfin_pipeline.storage import Lake, parquet_key, raw_companyfacts_key, raw_submissions_key

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_CIKS = {320193: "AAPL", 789019: "MSFT", 104169: "WMT", 1326801: "META", 100493: "TSN"}
TABLES = ("facts", "companies", "former_names", "filings")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True, type=dt.date.fromisoformat)
    args = ap.parse_args()
    lake = Lake(Settings.from_env())
    out = ROOT / "data" / "fixtures"
    out.mkdir(parents=True, exist_ok=True)
    ciks = list(FIXTURE_CIKS)
    summary = {}
    for t in TABLES:
        table = pq.read_table(lake.local_path(parquet_key(t, args.date)))
        sub = table.filter(pc.is_in(table["cik"], value_set=__import__("pyarrow").array(ciks, "int32")))
        pq.write_table(sub, out / f"{t}.parquet", compression="zstd")
        summary[t] = sub.num_rows

    sec = ROOT / "pipeline" / "fixtures" / "sec"
    sec.mkdir(parents=True, exist_ok=True)
    for cik, ticker in FIXTURE_CIKS.items():
        shutil.copyfile(lake.local_path(raw_companyfacts_key(args.date, cik)), sec / f"companyfacts_{ticker}.json.gz")
        shutil.copyfile(lake.local_path(raw_submissions_key(args.date, cik)), sec / f"submissions_{ticker}.json.gz")
    # A trimmed tickers file: the fixture companies plus a few non-NYSE/Nasdaq rows for the universe test.
    probe_cache = ROOT / "data" / "raw" / "probe" / "company_tickers_exchange.json"
    if probe_cache.exists():
        full = json.loads(probe_cache.read_bytes())
        keep = [r for r in full["data"] if r[0] in FIXTURE_CIKS]
        others = [r for r in full["data"] if r[3] not in ("NYSE", "Nasdaq")][:3]
        trimmed = {"fields": full["fields"], "data": keep + others}
        (sec / "company_tickers_exchange.json.gz").write_bytes(
            gzip.compress(json.dumps(trimmed).encode(), mtime=0))
    (out / "fixture_manifest.json").write_text(json.dumps(
        {"source_run_date": args.date.isoformat(), "ciks": FIXTURE_CIKS, "rows": summary}, indent=2) + "\n")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
