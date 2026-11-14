"""Run dbt (in its own virtualenv) and summarize target/run_results.json for the run record and results/dbt.json."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import time
from collections import Counter
from pathlib import Path
from typing import Any

from secfin_pipeline.settings import Settings

log = logging.getLogger("secfin.dbt")


class DbtError(RuntimeError):
    pass


def dbt_target(settings: Settings) -> str:
    return os.environ.get("DBT_TARGET") or ("snowflake" if settings.warehouse == "snowflake" else "duckdb")


def run_dbt(settings: Settings, args: list[str], target: str | None = None) -> dict[str, Any]:
    target = target or dbt_target(settings)
    env = {**os.environ, "DUCKDB_PATH": str(settings.duckdb_path), "DBT_TARGET": target}
    cmd = [settings.dbt_bin, *args, "--profiles-dir", str(settings.dbt_project_dir), "--target", target]
    t0 = time.perf_counter()
    proc = subprocess.run(cmd, cwd=settings.dbt_project_dir, env=env, capture_output=True, text=True, check=False)
    seconds = time.perf_counter() - t0
    for line in proc.stdout.splitlines():
        if any(k in line for k in ("ERROR", "FAIL", "WARN", "Done.")):
            log.info("dbt", extra={"line": line.strip()[-300:]})
    summary = summarize(settings.dbt_project_dir / "target" / "run_results.json", target)
    summary["wall_seconds"] = round(seconds, 1)
    summary["exit_code"] = proc.returncode
    if proc.returncode != 0:
        tail = "\n".join(proc.stdout.splitlines()[-15:])
        raise DbtError(f"dbt {' '.join(args)} failed (exit {proc.returncode}): {tail[-1500:]}")
    return summary


def summarize(run_results: Path, target: str) -> dict[str, Any]:
    data = json.loads(run_results.read_text())
    kinds: dict[str, Counter[str]] = {k: Counter() for k in ("model", "test", "unit_test", "snapshot", "seed")}
    failing: list[dict[str, Any]] = []
    for r in data["results"]:
        kind = r["unique_id"].split(".", 1)[0]
        if kind in kinds:
            kinds[kind][r["status"]] += 1
        if r["status"] in ("fail", "error", "warn"):
            failing.append({"node": r["unique_id"], "status": r["status"], "failures": r.get("failures")})
    tests = kinds["test"]
    return {
        "target": target,
        "dbt_version": data["metadata"].get("dbt_version"),
        "elapsed_seconds": round(data.get("elapsed_time", 0.0), 1),
        "models": dict(kinds["model"]),
        "models_total": sum(kinds["model"].values()),
        "seeds": dict(kinds["seed"]),
        "snapshots": dict(kinds["snapshot"]),
        "tests": {s: tests.get(s, 0) for s in ("pass", "warn", "fail", "error", "skipped")},
        "tests_total": sum(tests.values()),
        "unit_tests": {s: kinds["unit_test"].get(s, 0) for s in ("pass", "fail", "error", "skipped")},
        "unit_tests_total": sum(kinds["unit_test"].values()),
        "not_passing": failing,
    }
