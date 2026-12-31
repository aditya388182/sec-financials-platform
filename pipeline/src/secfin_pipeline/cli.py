"""`secfin` command line. Each subcommand is one pipeline step (the DAG calls the same functions)."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import sys
import time
from typing import Any

from secfin_pipeline import steps
from secfin_pipeline.jsonlog import setup_logging
from secfin_pipeline.results import write_result
from secfin_pipeline.settings import Settings
from secfin_pipeline.storage import Lake
from secfin_pipeline.universe import build_universe, write_csv

log = logging.getLogger("secfin.cli")


def _date(s: str) -> dt.date:
    return dt.date.fromisoformat(s)


def cmd_universe(args: argparse.Namespace, settings: Settings) -> None:
    client = steps.make_client(settings)
    try:
        rows, meta = build_universe(client, dt.datetime.now(dt.UTC).date(), size=args.size)
    finally:
        client.close()
    write_csv(rows, settings.universe_csv)
    meta["client"] = client.stats.as_dict()
    meta["universe_csv"] = str(settings.universe_csv.relative_to(settings.universe_csv.parents[2]))
    meta["date"] = dt.datetime.now(dt.UTC).date().isoformat()
    write_result("universe", meta, command="make universe")
    print(json.dumps({k: meta[k] for k in ("count", "frame", "revenue_tags_used")}))


def _sum_clients(*clients: dict[str, Any]) -> dict[str, Any]:
    out = {"requests": 0, "retries": 0, "http_429": 0, "bytes_downloaded": 0, "bytes_decoded": 0}
    for c in clients:
        for k in out:
            out[k] += c.get(k, 0)
    out["max_requests_in_any_1s_window"] = max((c.get("max_requests_in_any_1s_window", 0) for c in clients), default=0)
    return out


def cmd_backfill(args: argparse.Namespace, settings: Settings) -> None:
    """Full extraction of the universe into the lake (S3 + local Parquet). One shared client, so the
    max-requests-per-second figure covers the whole run."""
    run_date = args.date
    lake = Lake(settings)
    client = steps.make_client(settings)
    t0 = time.perf_counter()
    try:
        state = {} if args.ignore_state else None
        det = steps.step_detect(settings, run_date, backfill=True, lake=lake, client=client, state=state)
        batches = steps.changed_batches(settings, run_date, lake=lake)
        for i, b in enumerate(batches):
            steps.step_extract(settings, run_date, b, i, lake=lake, client=client, state=state or {}, force=True)
        t_extract = time.perf_counter() - t0
        flat = steps.step_flatten(settings, run_date, lake=lake)
    finally:
        client.close()
    wall = time.perf_counter() - t0
    manifests = steps.extract_manifests(lake, run_date)
    ex = [e for m in manifests for e in m["extractions"]]
    detect = lake.get_json(f"manifests/date={run_date.isoformat()}/detect.json")
    raw_sub = sum(lake.local_path(d["submissions_key"]).stat().st_size for d in detect["detections"])
    payload = {
        "run_date": run_date.isoformat(),
        "companies": det["ciks"],
        "companyfacts_written": sum(e["status"] == "written" for e in ex),
        "companyfacts_not_found": sum(e["status"] == "not_found" for e in ex),
        "filings_seen": sum(d["periodic_filings"] for d in detect["detections"]),
        "fact_rows": flat["fact_rows"],
        "values_rounded_to_6dp": flat["values_rounded_to_6dp"],
        "raw_json_bytes": sum(e["json_bytes"] for e in ex),
        "raw_gzip_bytes_companyfacts": sum(e["stored_bytes"] for e in ex),
        "raw_gzip_bytes_submissions": raw_sub,
        "parquet_bytes": flat["parquet_bytes"],
        "parquet_bytes_total": sum(flat["parquet_bytes"].values()),
        "wall_seconds": round(wall, 1),
        "extract_seconds": round(t_extract, 1),
        "flatten_seconds": flat["seconds"],
        "requests": client.stats.requests,
        "retries": client.stats.retries,
        "http_429": client.stats.http_429,
        "bytes_downloaded": client.stats.bytes_downloaded,
        "max_requests_in_any_1s_window": client.stats.max_requests_in_any_second(),
        "rate_cap_per_second": settings.sec_rate_per_second,
        "s3_bucket": settings.data_bucket,
        "s3_endpoint": "none (local folder)" if settings.lake_backend == "local"
        else "moto (local)" if settings.s3_endpoint_url else "aws",
    }
    if not args.no_result:
        target = "backfill-extract-local" if settings.lake_backend == "local" else "backfill-extract"
        write_result("backfill", payload, command=f"make {target} DATE={run_date.isoformat()}")
    print(
        json.dumps(
            {
                k: payload[k]
                for k in ("companies", "fact_rows", "requests", "max_requests_in_any_1s_window", "wall_seconds")
            }
        )
    )


def cmd_reflatten(args: argparse.Namespace, settings: Settings) -> None:
    """Flatten an already extracted run again, from the saved raw files (no SEC requests), and correct
    results/backfill.json: the extraction figures stay as measured then, the flatten figures are replaced."""
    run_date = args.date
    lake = Lake(settings)
    path = settings.results_dir / "backfill.json"
    old = json.loads(path.read_text())
    if old["run_date"] != run_date.isoformat():
        raise SystemExit(f"{path} is for {old['run_date']}, not {run_date}")
    flat = steps.step_flatten(settings, run_date, lake=lake)
    ex = [e for m in steps.extract_manifests(lake, run_date) for e in m["extractions"]]
    keep = {k: v for k, v in old.items() if k not in ("commit", "dirty", "generated_at_utc", "command")}
    keep.update({
        "companyfacts_written": sum(e["status"] == "written" for e in ex),
        "companyfacts_not_found": sum(e["status"] == "not_found" for e in ex),
        "fact_rows": flat["fact_rows"],
        "values_rounded_to_6dp": flat["values_rounded_to_6dp"],
        "raw_json_bytes": sum(e["json_bytes"] for e in ex),
        "raw_gzip_bytes_companyfacts": sum(e["stored_bytes"] for e in ex),
        "parquet_bytes": flat["parquet_bytes"],
        "parquet_bytes_total": sum(flat["parquet_bytes"].values()),
        "flatten_seconds": flat["seconds"],
        "wall_seconds": round(old["extract_seconds"] + flat["seconds"], 1),
        "extraction_measured_at": {k: old.get("extraction_measured_at", old)[k]
                                   for k in ("commit", "generated_at_utc")},
        "note": "extraction figures (requests, bytes downloaded, extract_seconds) are from the SEC run in "
                "extraction_measured_at; flatten ran again from its saved files; wall_seconds is the sum of the two",
    })
    write_result("backfill", keep, command=f"make reflatten DATE={run_date.isoformat()}",
                 results_dir=settings.results_dir)
    print(json.dumps({k: flat[k] for k in ("companyfacts_flattened", "fact_rows", "filings")}))


def cmd_detect(args: argparse.Namespace, settings: Settings) -> None:
    print(json.dumps(steps.step_detect(settings, args.date, backfill=args.backfill)))


def cmd_extract(args: argparse.Namespace, settings: Settings) -> None:
    batches = steps.changed_batches(settings, args.date)
    for i, b in enumerate(batches):
        print(json.dumps(steps.step_extract(settings, args.date, b, i)))


def cmd_flatten(args: argparse.Namespace, settings: Settings) -> None:
    print(json.dumps(steps.step_flatten(settings, args.date)))


def cmd_record_state(args: argparse.Namespace, settings: Settings) -> None:
    print(json.dumps({"state_rows": steps.record_state(settings, args.date)}))


def cmd_load(args: argparse.Namespace, settings: Settings) -> None:
    from pathlib import Path

    from secfin_pipeline import load as ld

    frozen = {}
    if args.frozen:
        from secfin_pipeline.freeze import frozen_files, verify

        manifest = verify(Path(args.frozen))
        files, rebuild = frozen_files(Path(args.frozen), manifest["run_date"]), True
        frozen = {"universe_csv": Path(args.frozen) / "universe.csv", "input_sha256": manifest["input_sha256"]}
    elif args.fixture:
        files, rebuild = ld.fixture_files(Path(args.fixture)), True
    elif args.rebuild:
        files, rebuild = ld.all_files(Lake(settings)), True
    else:
        files, rebuild = ld.run_files(Lake(settings), args.date), False
    if settings.warehouse == "snowflake":
        counts = ld.load_snowflake(files, rebuild=rebuild, **frozen)
    elif settings.warehouse == "bigquery":
        counts = ld.load_bigquery(files, **frozen)
    elif settings.warehouse == "duckdb":
        counts = ld.load_duckdb(settings.duckdb_path, files, rebuild=rebuild, **frozen)
    else:
        raise ValueError(f"unknown WAREHOUSE {settings.warehouse!r}")
    print(json.dumps({"warehouse": settings.warehouse, "input_sha256": frozen.get("input_sha256"), "rows": counts}))


def cmd_freeze(args: argparse.Namespace, settings: Settings) -> None:
    from secfin_pipeline.freeze import freeze, verify
    from secfin_pipeline.settings import REPO_ROOT

    out = freeze(Lake(settings), args.date, settings.universe_csv, REPO_ROOT / "data" / "frozen")
    print(json.dumps({"frozen": str(out), "input_sha256": verify(out)["input_sha256"]}))


def cmd_dbt(args: argparse.Namespace, settings: Settings) -> None:
    from secfin_pipeline.coverage import assets_identity
    from secfin_pipeline.dbt_runner import run_dbt

    if settings.warehouse == "bigquery":
        # A second snapshot is a MERGE, and the sandbox has no DML: always build the snapshot from scratch.
        from secfin_pipeline.load import bigquery_client

        client = bigquery_client()
        client.delete_table(f"{client.project}.snapshots.snap_companies", not_found_ok=True)
    summary = run_dbt(settings, ["build"])
    # The snapshot must survive a second run without duplicates (SPEC 11): run it again, then its test.
    if settings.warehouse == "bigquery":
        second_run: Any = "not run: the BigQuery sandbox has no DML, and a second snapshot is a MERGE"
    else:
        snap2 = run_dbt(settings, ["snapshot"])
        rerun_test = run_dbt(settings, ["test", "--select", "assert_snapshot_no_duplicates"])
        second_run = {"snapshots": snap2["snapshots"], "duplicate_test": rerun_test["tests"]}
    from secfin_pipeline.warehouse import query

    snap_rows = query(settings, "select count(*) as n, count(distinct cik) as ciks from snapshots.snap_companies")[0]
    summary["snapshot_second_run"] = second_run
    summary["snapshot_rows"] = int(snap_rows["n"])
    summary["snapshot_ciks"] = int(snap_rows["ciks"])
    summary["assets_identity"] = assets_identity(settings)
    summary["duckdb_path"] = settings.duckdb_path.name if settings.warehouse == "duckdb" else None
    if not args.no_result:
        write_result(args.result_name, summary, command=args.result_command)
    print(json.dumps({k: summary[k] for k in ("target", "models_total", "tests", "unit_tests", "snapshot_rows")}))


def cmd_coverage(args: argparse.Namespace, settings: Settings) -> None:
    from secfin_pipeline.coverage import coverage_report

    rep = coverage_report(settings)
    write_result("coverage", rep, command="make coverage")
    print(json.dumps({"universe_coverage_pct": rep["universe_coverage_pct"], "window": rep["window"]}))


def cmd_crosscheck(args: argparse.Namespace, settings: Settings) -> None:
    from secfin_pipeline.crosscheck import crosscheck

    client = steps.make_client(settings)
    try:
        rep = crosscheck(settings, client, sample_size=args.sample, seed=args.seed)
    finally:
        client.close()
    rep["client"] = client.stats.as_dict()
    write_result("crosscheck", rep, command="make crosscheck")
    print(json.dumps({k: rep[k] for k in ("sample_size", "matches", "mismatches", "mismatch_reasons")}))


def cmd_publish(args: argparse.Namespace, settings: Settings) -> None:
    from pathlib import Path

    from secfin_pipeline.publish import publish

    def _read(path: str | None) -> dict | None:
        return json.loads(Path(path).read_text()) if path and Path(path).exists() else None

    run_id = args.run_id or f"manual-{dt.datetime.now(dt.UTC):%Y%m%dT%H%M%SZ}"
    res = publish(settings, run_id, dbt_summary=_read(args.dbt_summary), coverage_summary=_read(args.coverage))
    print(json.dumps({"publish_id": res["publish_id"], "row_counts": res["row_counts"], "seconds": res["seconds"]}))


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="secfin")
    sub = p.add_subparsers(dest="cmd", required=True)
    u = sub.add_parser("universe", help="select the universe from SEC frames")
    u.add_argument("--size", type=int, default=500)
    u.set_defaults(fn=cmd_universe)
    b = sub.add_parser("backfill-extract", help="detect + extract + flatten for every universe CIK")
    b.add_argument("--date", type=_date, default=dt.datetime.now(dt.UTC).date())
    b.add_argument("--ignore-state", action="store_true", help="do not read pipeline.filing_state")
    b.add_argument("--no-result", action="store_true")
    b.set_defaults(fn=cmd_backfill)
    r = sub.add_parser("reflatten", help="flatten a saved run again, without calling SEC")
    r.add_argument("--date", type=_date, required=True)
    r.set_defaults(fn=cmd_reflatten)
    for name, fn in (
        ("detect", cmd_detect),
        ("extract", cmd_extract),
        ("flatten", cmd_flatten),
        ("record-state", cmd_record_state),
    ):
        s = sub.add_parser(name)
        s.add_argument("--date", type=_date, required=True)
        if name == "detect":
            s.add_argument("--backfill", action="store_true")
        s.set_defaults(fn=fn)
    ld = sub.add_parser("load", help="load Parquet into the warehouse raw schema")
    ld.add_argument("--date", type=_date)
    ld.add_argument("--rebuild", action="store_true", help="recreate raw tables from every Parquet in the lake")
    ld.add_argument("--frozen", help="load a frozen input directory (checksums verified)")
    ld.add_argument("--fixture", help="load the committed fixture directory instead of the lake")
    ld.set_defaults(fn=cmd_load)
    fz = sub.add_parser("freeze", help="copy one run's Parquet to data/frozen/<date> with checksums")
    fz.add_argument("--date", type=_date, required=True)
    fz.set_defaults(fn=cmd_freeze)
    d = sub.add_parser("dbt", help="dbt build + snapshot rerun; writes results/dbt.json")
    d.add_argument("--no-result", action="store_true")
    d.add_argument("--result-name", default="dbt")
    d.add_argument("--result-command", default="make dbt")
    d.set_defaults(fn=cmd_dbt)
    c = sub.add_parser("coverage", help="coverage report -> results/coverage.json")
    c.set_defaults(fn=cmd_coverage)
    x = sub.add_parser("crosscheck", help="compare a seeded sample with SEC frames -> results/crosscheck.json")
    x.add_argument("--sample", type=int, default=100)
    x.add_argument("--seed", type=int, default=20261114)
    x.set_defaults(fn=cmd_crosscheck)
    pb = sub.add_parser("publish", help="atomic publish of the marts to Postgres serving tables")
    pb.add_argument("--run-id")
    pb.add_argument("--dbt-summary", help="path to a dbt summary JSON (e.g. results/dbt.json)")
    pb.add_argument("--coverage", help="path to a coverage JSON (e.g. results/coverage.json)")
    pb.set_defaults(fn=cmd_publish)
    return p


def main(argv: list[str] | None = None) -> None:
    setup_logging()
    args = build_parser().parse_args(argv)
    settings = Settings.from_env()
    try:
        args.fn(args, settings)
    except Exception:
        log.exception("command failed", extra={"cmd": args.cmd})
        sys.exit(1)


if __name__ == "__main__":
    main()
