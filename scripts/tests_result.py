"""results/tests.json: counts per test suite (SPEC 11) and JaCoCo line coverage, read from the suites' own reports.
A suite whose report is missing is recorded as MISSING (never estimated). Run: make test && make e2e && make tests-json
"""

from __future__ import annotations

import csv
import glob
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from secfin_pipeline.results import write_result

ROOT = Path(__file__).resolve().parents[1]
MISSING = "MISSING"


def junit(paths: list[str]) -> dict[str, Any] | str:
    if not paths:
        return MISSING
    tot = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    for p in paths:
        root = ET.parse(p).getroot()  # noqa: S314 (our own test reports, not untrusted input)
        suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
        for s in suites:
            for k in tot:
                tot[k] += int(s.get(k, 0) or 0)
    tot["passed"] = tot["tests"] - tot["failures"] - tot["errors"] - tot["skipped"]
    return tot


def surefire() -> dict[str, Any] | str:
    files = sorted(glob.glob(str(ROOT / "api/target/surefire-reports/TEST-*.xml")))
    if not files:
        return MISSING
    out = junit(files)
    assert isinstance(out, dict)
    out["by_class"] = {}
    for f in files:
        r = ET.parse(f).getroot()  # noqa: S314 (our own test reports)
        out["by_class"][r.get("name", "").split(".")[-1]] = int(r.get("tests", 0))
    return out


def jacoco() -> dict[str, Any] | str:
    p = ROOT / "api/target/site/jacoco/jacoco.csv"
    if not p.exists():
        return MISSING
    rows = list(csv.DictReader(p.open()))
    missed = sum(int(r["LINE_MISSED"]) for r in rows)
    covered = sum(int(r["LINE_COVERED"]) for r in rows)
    return {"lines_covered": covered, "lines_total": covered + missed,
            "line_coverage_pct": round(100 * covered / (covered + missed), 1) if covered + missed else None}


def vitest() -> dict[str, Any] | str:
    p = ROOT / "reports/web-unit.log"
    if not p.exists():
        return MISSING
    text = re.sub(r"\x1b\[[0-9;]*m", "", p.read_text())
    files = re.search(r"Test Files\s+(\d+) passed(?: \| (\d+) failed)?", text)
    tests = re.search(r"Tests\s+(?:(\d+) failed \| )?(\d+) passed", text)
    if not tests:
        return MISSING
    return {"test_files": int(files.group(1)) if files else None, "passed": int(tests.group(2)),
            "failures": int(tests.group(1) or 0), "tests": int(tests.group(2)) + int(tests.group(1) or 0)}


def dbt(name: str) -> dict[str, Any] | str:
    p = ROOT / f"results/{name}.json"
    if not p.exists():
        return MISSING
    d = json.loads(p.read_text())
    return {"target": d.get("target"), "data_tests": d.get("tests"), "unit_tests": d.get("unit_tests"),
            "models": d.get("models_total"), "from": f"results/{name}.json"}


def main() -> None:
    suites = {
        "pipeline_pytest": junit(sorted(glob.glob(str(ROOT / "reports/pytest.xml")))),
        "live_sec_contract": junit(sorted(glob.glob(str(ROOT / "reports/pytest-live.xml")))),
        "dbt_full_universe": dbt("dbt"),
        "dbt_fixture": dbt("dbt_fixture"),
        "api_mvn_verify": surefire(),
        "api_jacoco": jacoco(),
        "web_unit_vitest": vitest(),
        "e2e_cypress_axe": junit(sorted(glob.glob(str(ROOT / "reports/cypress-*.xml")))),
    }
    missing = [k for k, v in suites.items() if v == MISSING]
    write_result("tests", {"suites": suites, "missing": missing,
                           "note": "the load test is reported in api_latency.json; Cypress runs with 1 retry in run mode"},
                 command="make tests-json")
    print(json.dumps({k: (v if isinstance(v, str) else {kk: vv for kk, vv in v.items() if kk != "by_class"})
                      for k, v in suites.items()}, indent=1))


if __name__ == "__main__":
    main()
