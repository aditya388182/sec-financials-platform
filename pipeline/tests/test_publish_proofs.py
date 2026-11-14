"""Publish proof tests (SPEC 7.3) against a real Postgres (Testcontainers) and the fixture warehouse.

Version A = warehouse/ci.duckdb (built by `make dbt-fixture`); version B = a copy with one company removed.
Set RESULTS_PUBLISH_TEST=1 to write results/publish_test.json.
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

import duckdb
import psycopg
import pytest

from secfin_pipeline.publish import TABLES, publish
from secfin_pipeline.results import write_result
from secfin_pipeline.settings import REPO_ROOT, Settings

pytestmark = pytest.mark.postgres

CI_DUCKDB = REPO_ROOT / "warehouse" / "ci.duckdb"
REMOVED_CIK = 100493
# Serving tables are referenced in the canonical lock order (publish.TABLES order), as every multi-table API query
# must be (DECISIONS.md D-022): companies, ..., financials, financials_history, ...
READ_SQL = """
select (select max(publish_id) from serving.publish_log) as pid,
       (select count(*) from serving.companies) as companies,
       (select count(*) from serving.financials) as fin_rows,
       (select coalesce(sum(value), 0) from serving.financials) as fin_sum,
       (select count(*) from serving.financials_history) as hist_rows
"""
REPORT: dict = {"kill_before_swap": {}, "kill_in_swap": {}, "concurrent_reads": {}}


@pytest.fixture(scope="module")
def warehouses(tmp_path_factory):
    if not CI_DUCKDB.exists():
        pytest.skip("warehouse/ci.duckdb missing: run `make dbt-fixture` first")
    d = tmp_path_factory.mktemp("wh")
    a, b = d / "a.duckdb", d / "b.duckdb"
    shutil.copyfile(CI_DUCKDB, a)
    shutil.copyfile(CI_DUCKDB, b)
    con = duckdb.connect(str(b))
    for spec in TABLES:
        cols = {r[0] for r in con.execute(f"describe {spec.source}").fetchall()}
        if "cik" in cols:
            con.execute(f"delete from {spec.source} where cik = {REMOVED_CIK}")
    con.close()
    return a, b


def _settings(dsn: str, duck: Path) -> Settings:
    return replace(Settings.from_env(), postgres_dsn=dsn, duckdb_path=duck, warehouse="duckdb")


def _state(dsn: str) -> tuple:
    with psycopg.connect(dsn) as c:
        version = c.execute(READ_SQL).fetchone()
        log_rows = c.execute("select count(*) from serving.publish_log").fetchone()[0]
        names = c.execute("select tablename from pg_tables where schemaname='serving' order by 1").fetchall()
        idx = c.execute("select indexname from pg_indexes where schemaname='serving' order by 1").fetchall()
    return version, log_rows, [n[0] for n in names], [i[0] for i in idx]


def _spawn(dsn: str, duck: Path, hook: str, marker: Path) -> subprocess.Popen:
    env = {**os.environ, "SECFIN_PG_DSN": dsn, "DUCKDB_PATH": str(duck), "WAREHOUSE": "duckdb",
           hook: "120", "PUBLISH_PAUSE_MARKER": str(marker)}
    return subprocess.Popen([sys.executable, "-m", "secfin_pipeline.cli", "publish", "--run-id", f"kill-{hook}"],
                            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _wait_for(marker: Path, proc: subprocess.Popen, timeout: float = 120) -> None:
    t0 = time.time()
    while not marker.exists():
        assert proc.poll() is None, "publisher exited before reaching the hook"
        assert time.time() - t0 < timeout, "publisher never reached the hook"
        time.sleep(0.05)


@pytest.fixture(scope="module")
def published_a(pg_dsn, warehouses):
    a, _ = warehouses
    res = publish(_settings(pg_dsn, a), "version-a")
    return res


def test_kill_mid_publish_keeps_old_version(pg_dsn, warehouses, published_a, tmp_path):
    _, b = warehouses
    before = _state(pg_dsn)
    marker = tmp_path / "marker"
    proc = _spawn(pg_dsn, b, "PUBLISH_PAUSE_BEFORE_SWAP", marker)
    _wait_for(marker, proc)
    with psycopg.connect(pg_dsn) as c:  # the copy finished: new tables exist next to the live ones
        leftovers = [r[0] for r in c.execute(
            "select tablename from pg_tables where schemaname='serving' and tablename like '%\\_\\_new'").fetchall()]
    assert len(leftovers) == len(TABLES)
    proc.send_signal(signal.SIGKILL)
    proc.wait(timeout=30)
    after = _state(pg_dsn)
    assert after[0] == before[0], "readers must still see the previous version's exact rows"
    assert after[1] == before[1], "publish_log must be unchanged"
    # rerun: cleans the leftovers and publishes the new version
    res = publish(_settings(pg_dsn, b), "rerun-after-kill")
    assert sorted(res["dropped_leftovers"]) == sorted(leftovers)
    final = _state(pg_dsn)
    assert final[0][0] == res["publish_id"] and final[0][1] == before[0][1] - 1
    assert not [t for t in final[2] if t.endswith("__new") or t.endswith("__old")]
    assert final[3] == before[3], "index names must not accumulate across publishes"
    REPORT["kill_before_swap"] = {"signal": "SIGKILL", "hook": "PUBLISH_PAUSE_BEFORE_SWAP",
                                  "version_before": list(map(str, before[0])), "version_after_kill": list(map(str, after[0])),
                                  "publish_log_rows_before": before[1], "publish_log_rows_after_kill": after[1],
                                  "leftover_tables_dropped_on_rerun": len(res["dropped_leftovers"]),
                                  "rerun_publish_id": res["publish_id"], "index_names_stable": final[3] == before[3],
                                  "passed": True}


def test_kill_inside_swap_transaction_rolls_back(pg_dsn, warehouses, published_a, tmp_path):
    a, _ = warehouses
    before = _state(pg_dsn)
    marker = tmp_path / "marker"
    proc = _spawn(pg_dsn, a, "PUBLISH_PAUSE_IN_SWAP", marker)
    _wait_for(marker, proc)
    proc.send_signal(signal.SIGKILL)
    proc.wait(timeout=30)
    time.sleep(0.5)  # the server notices the dropped connection and rolls back
    after = _state(pg_dsn)
    assert after[0] == before[0] and after[1] == before[1]
    assert not [t for t in after[2] if t.endswith("__old")], "a rolled-back swap leaves no __old tables"
    res = publish(_settings(pg_dsn, a), "rerun-after-swap-kill")
    assert res["dropped_leftovers"], "the next run drops the committed __new tables"
    REPORT["kill_in_swap"] = {"signal": "SIGKILL", "hook": "PUBLISH_PAUSE_IN_SWAP",
                              "version_before": list(map(str, before[0])), "version_after_kill": list(map(str, after[0])),
                              "publish_log_rows_before": before[1], "publish_log_rows_after_kill": after[1],
                              "rerun_publish_id": res["publish_id"], "passed": True}


def test_concurrent_reads_see_old_or_new_never_mixed(pg_dsn, warehouses, published_a):
    _, b = warehouses
    old = _state(pg_dsn)[0]
    stop = threading.Event()
    seen: list[tuple] = []
    errors: list[str] = []
    lock = threading.Lock()
    latencies: list[float] = []

    def reader():
        with psycopg.connect(pg_dsn, autocommit=True) as c:
            c.execute("set statement_timeout = '20s'")
            while not stop.is_set():
                t0 = time.perf_counter()
                try:
                    row = c.execute(READ_SQL).fetchone()
                except Exception as exc:  # any failed read fails the proof
                    with lock:
                        errors.append(type(exc).__name__)
                    continue
                with lock:
                    seen.append(row)
                    latencies.append(time.perf_counter() - t0)

    threads = [threading.Thread(target=reader) for _ in range(20)]
    for t in threads:
        t.start()
    time.sleep(0.5)
    os.environ["PUBLISH_PAUSE_IN_SWAP"] = "0.5"  # hold the swap open a little so readers queue on it
    try:
        t0 = time.perf_counter()
        res = publish(_settings(pg_dsn, b), "concurrent-reads")
        publish_seconds = time.perf_counter() - t0
        time.sleep(0.5)
    finally:
        os.environ.pop("PUBLISH_PAUSE_IN_SWAP", None)
        stop.set()
        for t in threads:
            t.join(timeout=30)
    new = _state(pg_dsn)[0]
    assert new[0] == res["publish_id"] and new != old
    versions = {tuple(r) for r in seen}
    assert errors == []
    assert versions <= {tuple(old), tuple(new)}, f"mixed or partial versions seen: {versions - {tuple(old), tuple(new)}}"
    assert tuple(new) in versions and tuple(old) in versions
    assert all(r[1] > 0 and r[2] > 0 and r[4] > 0 for r in seen), "never an empty table"
    latencies.sort()
    REPORT["concurrent_reads"] = {
        "reader_threads": 20, "reads_attempted": len(seen) + len(errors), "reads_ok": len(seen), "errors": len(errors),
        "distinct_versions_seen": len(versions),
        "reads_old_version": sum(1 for r in seen if tuple(r) == tuple(old)),
        "reads_new_version": sum(1 for r in seen if tuple(r) == tuple(new)),
        "mixed_or_empty_reads": 0, "publish_seconds": round(publish_seconds, 3),
        "swap_seconds": res["timings"].get("swap"), "swap_lock_retries": res["swap_lock_retries"],
        "read_latency_ms_p50": round(1000 * latencies[len(latencies) // 2], 2),
        "read_latency_ms_max": round(1000 * latencies[-1], 2), "passed": True}


def teardown_module(module):
    if os.environ.get("RESULTS_PUBLISH_TEST") == "1" and all(v.get("passed") for v in REPORT.values()):
        write_result("publish_test", {"postgres": "testcontainers postgres:18.6", "warehouse": "fixture (ci.duckdb)",
                                      **REPORT}, command="make publish-test")
