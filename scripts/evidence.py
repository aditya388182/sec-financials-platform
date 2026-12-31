"""Numbers for the README and the resume bullets, read only from results/*.json (never typed).

  python scripts/evidence.py readme    # rewrites the block between <!-- numbers:start --> and <!-- numbers:end --> in README.md
  python scripts/evidence.py bullets   # prints the three resume bullets; absent keys print MISSING
  python scripts/evidence.py done      # prints every results/*.json value as Markdown
  python scripts/evidence.py donefile  # writes that (plus the table and bullets) into DONE.md section 2
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
MISSING = "MISSING"


def load(name: str) -> dict[str, Any] | None:
    p = RESULTS / f"{name}.json"
    return json.loads(p.read_text()) if p.exists() else None


def get(name: str, *path: str | int) -> Any:
    d: Any = load(name)
    for k in path:
        if d is None:
            return MISSING
        try:
            d = d[k]
        except (KeyError, IndexError, TypeError):
            return MISSING
    return MISSING if d is None else d


def fmt_int(v: Any) -> str:
    return f"{v:,}" if isinstance(v, int) else str(v)


def rows() -> list[tuple[str, str, str]]:
    def tests_total(name: str) -> Any:
        t = get(name, "tests")
        return sum(t.values()) if isinstance(t, dict) else MISSING

    return [
        ("Universe (companies)", fmt_int(get("universe", "count")), "universe.json"),
        ("Revenue frame used", str(get("universe", "frame")), "universe.json"),
        ("Fact rows in the full backfill", fmt_int(get("backfill", "fact_rows")), "backfill.json"),
        ("SEC requests in the backfill", fmt_int(get("backfill", "requests")), "backfill.json"),
        ("Highest SEC requests in any 1 s window (cap 8)", str(get("backfill", "max_requests_in_any_1s_window")), "backfill.json"),
        ("Backfill wall time (s)", str(get("backfill", "wall_seconds")), "backfill.json"),
        ("dbt data tests on the full universe (pass / warn / fail)",
         f"{get('dbt', 'tests', 'pass')} / {get('dbt', 'tests', 'warn')} / {get('dbt', 'tests', 'fail')}", "dbt.json"),
        ("dbt unit tests passing", str(get("dbt", "unit_tests", "pass")), "dbt.json"),
        ("Assets = liabilities + equity within 0.5% (pass rate %)", str(get("dbt", "assets_identity", "pass_rate_pct")), "dbt.json"),
        ("Coverage of the last 12 quarters (% of company-quarters)", str(get("coverage", "universe_coverage_pct")), "coverage.json"),
        ("Frames cross-check matches (of sample)",
         f"{get('crosscheck', 'matches')} / {get('crosscheck', 'sample_size')}", "crosscheck.json"),
        ("Kill-mid-publish: old version kept", str(get("publish_test", "kill_before_swap", "passed")), "publish_test.json"),
        ("Kill-mid-publish against the API: 200 with the old X-Data-Version",
         str(get("publish_test_api", "passed")), "publish_test_api.json"),
        ("Kill-in-swap: rolled back", str(get("publish_test", "kill_in_swap", "passed")), "publish_test.json"),
        ("Concurrent reads during a publish (reads / errors / mixed)",
         f"{fmt_int(get('publish_test', 'concurrent_reads', 'reads_attempted'))} / {get('publish_test', 'concurrent_reads', 'errors')}"
         f" / {get('publish_test', 'concurrent_reads', 'mixed_or_empty_reads')}", "publish_test.json"),
        ("Pipeline tests (pytest)", str(get("tests", "suites", "pipeline_pytest", "passed")), "tests.json"),
        ("API tests (mvnw verify)", str(get("tests", "suites", "api_mvn_verify", "passed")), "tests.json"),
        ("API line coverage (JaCoCo %)", str(get("tests", "suites", "api_jacoco", "line_coverage_pct")), "tests.json"),
        ("Web unit tests", str(get("tests", "suites", "web_unit_vitest", "passed")), "tests.json"),
        ("Cypress e2e tests (axe on every page)", str(get("tests", "suites", "e2e_cypress_axe", "passed")), "tests.json"),
        ("API latency p50 / p95 / p99 ms (local Gatling)",
         f"{get('api_latency', 'latency_ms', 'p50')} / {get('api_latency', 'latency_ms', 'p95')} / {get('api_latency', 'latency_ms', 'p99')}",
         "api_latency.json"),
        ("Full Airflow DAG run (status, wall s)",
         f"{get('airflow_run', 'full_run', 'status')}, {get('airflow_run', 'full_run', 'wall_seconds')}", "airflow_run.json"),
        ("dbt on BigQuery, data tests (pass / warn / fail)",
         f"{get('dbt_bigquery', 'tests', 'pass')} / {get('dbt_bigquery', 'tests', 'warn')} / {get('dbt_bigquery', 'tests', 'fail')}",
         "dbt_bigquery.json"),
        ("BigQuery vs DuckDB marts match exactly",
         str(get("adapter_diff", "pairs", "duckdb_vs_bigquery", "exact_match")), "adapter_diff.json"),
        ("BigQuery bytes processed, one company series: plain / partitioned and clustered",
         f"{fmt_int(get('bigquery_cost', 'variants', 'plain', 'queries', 'company_series', 'bytes_processed'))} / "
         f"{fmt_int(get('bigquery_cost', 'variants', 'partitioned_and_clustered', 'queries', 'company_series', 'bytes_processed'))}",
         "bigquery_cost.json"),
        ("dbt on Snowflake, data tests (pass / warn / fail)",
         f"{get('dbt_snowflake', 'tests', 'pass')} / {get('dbt_snowflake', 'tests', 'warn')} / {get('dbt_snowflake', 'tests', 'fail')}",
         "dbt_snowflake.json"),
        ("Snowflake vs DuckDB marts match exactly",
         str(get("adapter_diff", "pairs", "duckdb_vs_snowflake", "exact_match")), "adapter_diff.json (Phase 7a)"),
        ("Snowflake credits used", str(get("snowflake_cost", "total_credits")), "snowflake_cost.json (Phase 7a)"),
        ("Production smoke test passed", str(get("deploy_smoke", "passed")), "deploy_smoke.json (Phase 7b)"),
    ]


def readme() -> None:
    table = ["| Measure | Value | Source |", "|---|---|---|"]
    table += [f"| {a} | {b} | `results/{c.split(' ')[0]}`{c[len(c.split(' ')[0]):]} |" for a, b, c in rows()]
    commits = sorted({str(get(p.stem, "commit"))[:7] for p in RESULTS.glob("*.json")})
    block = ("<!-- numbers:start (generated by `make readme` from results/*.json; do not edit) -->\n"
             + "\n".join(table) + f"\n\nResults generated at commits: {', '.join(commits)}. MISSING = not measured yet.\n"
             + "<!-- numbers:end -->")
    p = ROOT / "README.md"
    text = p.read_text()
    start, end = text.index("<!-- numbers:start"), text.index("<!-- numbers:end -->") + len("<!-- numbers:end -->")
    p.write_text(text[:start] + block + text[end:])
    print(f"README.md numbers table: {len(rows())} rows")


def bullets() -> None:
    api_tests = get("tests", "suites", "api_mvn_verify", "passed")
    cov = get("tests", "suites", "api_jacoco", "line_coverage_pct")
    p95 = get("api_latency", "latency_ms", "p95")
    web = get("tests", "suites", "web_unit_vitest", "passed")
    e2e = get("tests", "suites", "e2e_cypress_axe", "passed")
    smoke = get("deploy_smoke", "passed")
    n = get("universe", "count")
    facts = get("backfill", "fact_rows")
    dbt_tests = get("dbt", "tests", "pass")
    unit = get("dbt", "unit_tests", "pass")
    coverage = get("coverage", "universe_coverage_pct")
    reads = get("publish_test", "concurrent_reads", "reads_attempted")
    errors = get("publish_test", "concurrent_reads", "errors")
    kill = get("publish_test", "kill_before_swap", "passed")
    snow = get("adapter_diff", "pairs", "duckdb_vs_snowflake", "exact_match")
    print(f"- Built a Java 21 Spring Boot REST API with a layered controller-service-repository design and dependency "
          f"injection: keyset pagination, ETag caching, API-key rate limiting, and Flyway migrations "
          f"({api_tests} JUnit/Testcontainers/jqwik/ArchUnit tests, {cov}% line coverage, p95 {p95} ms in a local load test).")
    print(f"- Built an Angular (RxJS) frontend for company search and financial charts ({web} unit tests, {e2e} Cypress "
          f"end-to-end tests with axe accessibility checks); JUnit 5 and Testcontainers integration tests; deployed to ECS "
          f"Fargate with Terraform and GitHub Actions (production smoke test passed: {smoke}).")
    target = "Snowflake" if snow is True else f"DuckDB (Snowflake adapter diff: {snow})"
    print(f"- Data: a daily Airflow pipeline loads SEC filings for {n} companies ({fmt_int(facts)} facts) into {target}; dbt models with {dbt_tests} data-quality tests and {unit} unit tests "
          f"({coverage}% quarter coverage) publish to PostgreSQL by atomic table swap, proven by a kill-mid-publish test "
          f"(passed: {kill}; {fmt_int(reads)} concurrent reads, {errors} errors).")


def done() -> None:
    for p in sorted(RESULTS.glob("*.json")):
        d = json.loads(p.read_text())
        print(f"\n### results/{p.name}\n")
        print(f"commit `{str(d.get('commit'))[:12]}` · dirty `{d.get('dirty')}` · generated {d.get('generated_at_utc')} · "
              f"command `{d.get('command')}`\n")
        body = {k: v for k, v in d.items() if k not in ("commit", "dirty", "generated_at_utc", "command")}
        if p.stem == "crosscheck":
            body["rows"] = f"{len(body.get('rows', []))} rows (see the file)"
        print("```json\n" + json.dumps(body, indent=1, default=str)[:6000] + "\n```")


def donefile() -> None:
    """Fill DONE.md between <!-- results:start --> and <!-- results:end --> with every results/*.json value."""
    import contextlib
    import io

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        print("Summary table (same generator as the README):\n")
        print("| Measure | Value | Source |\n|---|---|---|")
        for a, b, c in rows():
            print(f"| {a} | {b} | {c} |")
        print("\nResume bullets as `make bullets` prints them:\n")
        bullets()
        print("\nEvery results file, verbatim (long lists shortened):")
        done()
    p = ROOT / "DONE.md"
    text = p.read_text()
    start = text.index("<!-- results:start -->") + len("<!-- results:start -->")
    end = text.index("<!-- results:end -->")
    p.write_text(text[:start] + "\n" + buf.getvalue() + "\n" + text[end:])
    print("DONE.md results section written")


if __name__ == "__main__":
    {"readme": readme, "bullets": bullets, "done": done, "donefile": donefile}[sys.argv[1]]()
