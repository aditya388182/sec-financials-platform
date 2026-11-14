"""SPEC 7.3, API part of the kill-mid-publish proof: with the real API serving from Postgres, SIGKILL the publisher after
the copy and before the swap; the API keeps answering 200 with the previous X-Data-Version and the previous rows; the
rerun then publishes and the API moves to the new version.

Runs against the compose stack (make publish-test-api): SECFIN_API_URL (API base URL), SECFIN_PG_DSN (its database),
DUCKDB_PATH (a warehouse with the marts, e.g. warehouse/dev.duckdb). Skipped when SECFIN_API_URL is not set.
Writes results/publish_test_api.json when RESULTS_PUBLISH_TEST=1.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
import urllib.request
from dataclasses import replace
from pathlib import Path

import pytest

from secfin_pipeline.publish import publish
from secfin_pipeline.results import write_result
from secfin_pipeline.settings import Settings

API = os.environ.get("SECFIN_API_URL", "").rstrip("/")
pytestmark = pytest.mark.skipif(not API, reason="SECFIN_API_URL not set (needs the compose stack: make publish-test-api)")


def api(path: str) -> tuple[int, str, dict]:
    with urllib.request.urlopen(f"{API}{path}", timeout=10) as r:
        return r.status, r.headers.get("X-Data-Version", ""), json.loads(r.read())


def wait_for_version(expected: str, timeout: float = 45) -> str:
    """The API refreshes its data version every 30 s."""
    t0 = time.time()
    v = ""
    while time.time() - t0 < timeout:
        _, v, _ = api("/api/v1/metrics")
        if v == expected:
            return v
        time.sleep(1)
    return v


def test_api_keeps_serving_the_old_version_when_the_publisher_is_killed(tmp_path: Path):
    settings = replace(Settings.from_env(), warehouse="duckdb")
    status, before_version, before = api("/api/v1/companies/AAPL/financials?metrics=revenue&freq=annual")
    assert status == 200
    marker = tmp_path / "marker"
    env = {**os.environ, "PUBLISH_PAUSE_BEFORE_SWAP": "120", "PUBLISH_PAUSE_MARKER": str(marker), "WAREHOUSE": "duckdb"}
    proc = subprocess.Popen([sys.executable, "-m", "secfin_pipeline.cli", "publish", "--run-id", "kill-api-check"],
                            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    t0 = time.time()
    while not marker.exists():
        assert proc.poll() is None and time.time() - t0 < 300, "publisher never reached the pause"
        time.sleep(0.2)
    proc.send_signal(signal.SIGKILL)
    proc.wait(timeout=30)
    time.sleep(35)  # longer than the API's 30 s data-version refresh
    status_after, after_version, after = api("/api/v1/companies/AAPL/financials?metrics=revenue&freq=annual")
    assert status_after == 200
    assert after_version == before_version
    assert after == before
    res = publish(settings, "rerun-after-api-kill")
    new_version = wait_for_version(str(res["publish_id"]))
    assert new_version == str(res["publish_id"])
    if os.environ.get("RESULTS_PUBLISH_TEST") == "1":
        write_result("publish_test_api", {
            "api": API, "signal": "SIGKILL", "hook": "PUBLISH_PAUSE_BEFORE_SWAP",
            "x_data_version_before": before_version, "status_after_kill": status_after,
            "x_data_version_after_kill": after_version, "same_rows_after_kill": after == before,
            "rerun_publish_id": res["publish_id"], "dropped_leftovers": len(res["dropped_leftovers"]),
            "x_data_version_after_rerun": new_version, "passed": True,
        }, command="make publish-test-api")
