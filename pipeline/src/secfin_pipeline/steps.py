"""Pipeline steps shared by the CLI and the Airflow DAG. Each step reads and writes manifests in the lake,
so a task can be retried on its own and a rerun of the same logical date produces the same keys."""

from __future__ import annotations

import datetime as dt
import logging
import time
from typing import Any

from secfin_pipeline import extract as ex
from secfin_pipeline import state as st
from secfin_pipeline.checks import DataVolumeError
from secfin_pipeline.flatten import flatten_run
from secfin_pipeline.sec_client import SecClient
from secfin_pipeline.seeds import all_tags
from secfin_pipeline.settings import Settings
from secfin_pipeline.storage import Lake, manifest_key
from secfin_pipeline.universe import read_csv

log = logging.getLogger("secfin.steps")


def make_client(settings: Settings) -> SecClient:
    return SecClient(settings.sec_user_agent, rate_per_second=settings.sec_rate_per_second)


def universe_ciks(settings: Settings) -> list[int]:
    return [r.cik for r in read_csv(settings.universe_csv)]


def universe_tickers(settings: Settings) -> dict[int, tuple[str, str]]:
    return {r.cik: (r.ticker, r.exchange) for r in read_csv(settings.universe_csv)}


def step_detect(settings: Settings, run_date: dt.date, backfill: bool, lake: Lake | None = None,
                client: SecClient | None = None, state: dict[int, st.FilingState] | None = None) -> dict[str, Any]:
    lake = lake or Lake(settings)
    lake.ensure_bucket()
    own_client = client is None
    client = client or make_client(settings)
    try:
        if state is None:
            state = st.load_state(settings.postgres_dsn)
        t0 = time.perf_counter()
        det = ex.detect_new_filings(client, lake, universe_ciks(settings), run_date, state, backfill)
        manifest = {
            "run_date": run_date.isoformat(),
            "backfill": backfill,
            "detections": ex.to_dicts(det),
            "changed_ciks": sorted(d.cik for d in det if d.changed),
            "seconds": round(time.perf_counter() - t0, 3),
            "client": client.stats.as_dict(),
        }
    finally:
        if own_client:
            client.close()
    # A rerun of the same date starts clean: old extract manifests would otherwise leak into flatten.
    for key in lake.list_keys(f"manifests/date={run_date.isoformat()}/extract_"):
        lake.delete(key)
    lake.put_json(manifest_key(run_date, "detect"), manifest)
    return {"changed": len(manifest["changed_ciks"]), "ciks": len(det), "client": manifest["client"]}


def changed_batches(settings: Settings, run_date: dt.date, size: int = 50, lake: Lake | None = None) -> list[list[int]]:
    lake = lake or Lake(settings)
    changed = lake.get_json(manifest_key(run_date, "detect"))["changed_ciks"]
    return [changed[i:i + size] for i in range(0, len(changed), size)]


def step_extract(settings: Settings, run_date: dt.date, ciks: list[int], batch: int, lake: Lake | None = None,
                 client: SecClient | None = None, state: dict[int, st.FilingState] | None = None,
                 force: bool | None = None) -> dict[str, Any]:
    lake = lake or Lake(settings)
    own_client = client is None
    client = client or make_client(settings)
    try:
        if state is None:
            state = st.load_state(settings.postgres_dsn)
        if force is None:
            force = bool(lake.get_json(manifest_key(run_date, "detect")).get("backfill"))
        t0 = time.perf_counter()
        res = ex.extract_companyfacts(client, lake, ciks, run_date, state, force=force)
        manifest = {"run_date": run_date.isoformat(), "batch": batch, "extractions": ex.to_dicts(res),
                    "seconds": round(time.perf_counter() - t0, 3), "client": client.stats.as_dict()}
    finally:
        if own_client:
            client.close()
    lake.put_json(manifest_key(run_date, f"extract_{batch:04d}"), manifest)
    return {"batch": batch, "written": sum(r.status == "written" for r in res), "client": manifest["client"]}


def extract_manifests(lake: Lake, run_date: dt.date) -> list[dict[str, Any]]:
    prefix = f"manifests/date={run_date.isoformat()}/extract_"
    return [lake.get_json(k) for k in lake.list_keys(prefix)]


def step_flatten(settings: Settings, run_date: dt.date, lake: Lake | None = None) -> dict[str, Any]:
    lake = lake or Lake(settings)
    detect = lake.get_json(manifest_key(run_date, "detect"))
    extractions = [e for m in extract_manifests(lake, run_date) for e in m["extractions"]]
    missing = set(detect["changed_ciks"]) - {e["cik"] for e in extractions}
    if missing:
        raise DataVolumeError(f"flatten: {len(missing)} of {len(detect['changed_ciks'])} changed companies have no "
                              "extraction record; refusing to continue")
    written = [e for e in extractions if e["status"] == "written"]
    written.sort(key=lambda e: e["cik"])
    t0 = time.perf_counter()
    stats = flatten_run(
        lake, run_date,
        companyfacts=[(e["cik"], e["key"], e["sha256"]) for e in written],
        submissions=[(d["cik"], d["submissions_key"]) for d in detect["detections"]],
        tags=all_tags(),
        universe_tickers=universe_tickers(settings),
    )
    summary = {
        "run_date": run_date.isoformat(),
        "companyfacts_flattened": len(written),
        "fact_rows": stats.fact_rows,
        "values_rounded_to_6dp": stats.values_rounded,
        "rows_dropped_bad": stats.rows_dropped_bad,
        "companies": stats.companies,
        "former_names": stats.former_names,
        "filings": stats.filings,
        "parquet_bytes": stats.parquet_bytes,
        "seconds": round(time.perf_counter() - t0, 3),
    }
    lake.put_json(manifest_key(run_date, "flatten"), summary)
    return summary


def record_state(settings: Settings, run_date: dt.date, lake: Lake | None = None) -> int:
    """Called only after a successful publish: move filing_state forward for this run."""
    lake = lake or Lake(settings)
    detect = lake.get_json(manifest_key(run_date, "detect"))
    sha = {e["cik"]: e["sha256"] for m in extract_manifests(lake, run_date) for e in m["extractions"]
           if e["status"] in ("written", "unchanged")}
    rows = [
        st.FilingState(d["cik"], d["newest_accession"],
                       dt.date.fromisoformat(d["newest_filed"]) if d["newest_filed"] else None, sha.get(d["cik"]))
        for d in detect["detections"] if d["changed"]
    ]
    return st.upsert_state(settings.postgres_dsn, rows)
