# DONE.md

Status: Phases 0-6 and 8 are done and committed. Phase 7 needs your accounts: 7a (Snowflake) and 7b (AWS, DNS, GitHub,
deploy) are in [BLOCKERS.md](BLOCKERS.md), summarized in section 4. Every number in this file's section 2 is generated from
`results/*.json` by `scripts/evidence.py donefile`; nothing there is typed.

---

## 1. How to run it, and which ports to tunnel

Everything binds to 127.0.0.1 on the build box. From your laptop:

```bash
ssh -L 8081:127.0.0.1:8081 -L 8080:127.0.0.1:8080 -L 8088:127.0.0.1:8088 ubuntu@<build-box>
```

| Port | What | Started by |
|---|---|---|
| 8081 | the web app (nginx + Angular, proxies /api) | `make dev` |
| 8080 | the API directly (Swagger UI at /api/docs; actuator/prometheus) | `make dev` |
| 8088 | Airflow UI (no login locally) | `make airflow-up` |
| 4200 | Angular dev server (only while developing) | `cd web && npm start` |
| 8082 | e2e stack (only during `make e2e` / `make load`) | `make e2e` |

On the box right now the compose stack (Postgres, moto, API, web, Airflow) is running with the **full 500-company
universe** published (the Airflow backfill run's publish), so http://127.0.0.1:8081 shows real data.

From scratch on a new machine:
```bash
make toolchain          # Ubuntu 24.04: JDK 21, Node 24, uv + Python 3.12, Terraform, tflint, trivy, Cypress deps
cp .env.example .env    # SEC_USER_AGENT="Your Name your-email"
make dev                # builds images, publishes the committed 5-company fixture, starts API + web
make airflow-up         # Airflow; then `make backfill` or `make run-once DATE=... CONF='{"backfill": true}'`
make test && make e2e && make lint && make load
make results            # regenerates every result on a clean commit (needs a clean tree)
make help               # everything else
```

## 2. Test results and every results/*.json value

<!-- results:start -->
Summary table (same generator as the README):

| Measure | Value | Source |
|---|---|---|
| Universe (companies) | 500 | universe.json |
| Revenue frame used | CY2025 | universe.json |
| Fact rows in the full backfill | 1,158,863 | backfill.json |
| SEC requests in the backfill | 1,000 | backfill.json |
| Highest SEC requests in any 1 s window (cap 8) | 8 | backfill.json |
| Backfill wall time (s) | 155.6 | backfill.json |
| dbt data tests on the full universe (pass / warn / fail) | 105 / 1 / 0 | dbt.json |
| dbt unit tests passing | 5 | dbt.json |
| Assets = liabilities + equity within 0.5% (pass rate %) | 99.41 | dbt.json |
| Coverage of the last 12 quarters (% of company-quarters) | 83.56 | coverage.json |
| Frames cross-check matches (of sample) | 100 / 100 | crosscheck.json |
| Kill-mid-publish: old version kept | True | publish_test.json |
| Kill-mid-publish against the API: 200 with the old X-Data-Version | True | publish_test_api.json |
| Kill-in-swap: rolled back | True | publish_test.json |
| Concurrent reads during a publish (reads / errors / mixed) | 2,798 / 0 / 0 | publish_test.json |
| Pipeline tests (pytest) | 26 | tests.json |
| API tests (mvnw verify) | 38 | tests.json |
| API line coverage (JaCoCo %) | 92.0 | tests.json |
| Web unit tests | 13 | tests.json |
| Cypress e2e tests (axe on every page) | 8 | tests.json |
| API latency p50 / p95 / p99 ms (local Gatling) | 6.0 / 15.0 / 27.0 | api_latency.json |
| Full Airflow DAG run (status, wall s) | success, 279.7 | airflow_run.json |
| dbt on BigQuery, data tests (pass / warn / fail) | MISSING / MISSING / MISSING | dbt_bigquery.json |
| BigQuery vs DuckDB marts match exactly | MISSING | adapter_diff.json |
| BigQuery bytes processed, one company series: plain / partitioned and clustered | MISSING / MISSING | bigquery_cost.json |
| dbt on Snowflake, data tests (pass / warn / fail) | MISSING / MISSING / MISSING | dbt_snowflake.json |
| Snowflake vs DuckDB marts match exactly | MISSING | adapter_diff.json (Phase 7a) |
| Snowflake credits used | MISSING | snowflake_cost.json (Phase 7a) |
| Production smoke test passed | MISSING | deploy_smoke.json (Phase 7b) |

Resume bullets as `make bullets` prints them:

- Built a Java 21 Spring Boot REST API with a layered controller-service-repository design and dependency injection: keyset pagination, ETag caching, API-key rate limiting, and Flyway migrations (38 JUnit/Testcontainers/jqwik/ArchUnit tests, 92.0% line coverage, p95 15.0 ms in a local load test).
- Built an Angular (RxJS) frontend for company search and financial charts (13 unit tests, 8 Cypress end-to-end tests with axe accessibility checks); JUnit 5 and Testcontainers integration tests; deployed to ECS Fargate with Terraform and GitHub Actions (production smoke test passed: MISSING).
- Data: a daily Airflow pipeline loads SEC filings for 500 companies (1,158,863 facts) into DuckDB (Snowflake adapter diff: MISSING); dbt models with 105 data-quality tests and 5 unit tests (83.56% quarter coverage) publish to PostgreSQL by atomic table swap, proven by a kill-mid-publish test (passed: True; 2,798 concurrent reads, 0 errors).

Every results file, verbatim (long lists shortened):

### results/airflow_run.json

commit `0ac9d177f44a` · dirty `True` · generated 2026-11-14T04:17:25+00:00 · command `make airflow-run-json`

```json
{
 "environment": "local compose (LocalExecutor, Postgres metadata DB, moto S3, DuckDB)",
 "full_run": {
  "run_id": "manual__2026-11-14T03:30:10.486845+00:00",
  "logical_date": "2026-11-14",
  "mode": "backfill",
  "warehouse": "duckdb",
  "status": "success",
  "started_at": "2026-11-14 03:30:22.063212+00:00",
  "finished_at": "2026-11-14 03:35:01.777510+00:00",
  "wall_seconds": 279.7,
  "task_timings": {
   "publish": {
    "status": "success",
    "seconds": 39.856
   },
   "dbt_build": {
    "status": "success",
    "seconds": 44.199
   },
   "record_run": {
    "status": "success",
    "seconds": 0.595
   },
   "load_warehouse": {
    "status": "success",
    "seconds": 2.761
   },
   "coverage_report": {
    "status": "success",
    "seconds": 0.914
   },
   "detect_new_filings": {
    "status": "success",
    "seconds": 66.879
   },
   "flatten_to_parquet": {
    "status": "success",
    "seconds": 52.848
   },
   "extract_companyfacts[0]": {
    "status": "success",
    "seconds": 6.55
   },
   "extract_companyfacts[1]": {
    "status": "success",
    "seconds": 6.81
   },
   "extract_companyfacts[2]": {
    "status": "success",
    "seconds": 6.668
   },
   "extract_companyfacts[3]": {
    "status": "success",
    "seconds": 6.709
   },
   "extract_companyfacts[4]": {
    "status": "success",
    "seconds": 7.072
   },
   "extract_companyfacts[5]": {
    "status": "success",
    "seconds": 6.915
   },
   "extract_companyfacts[6]": {
    "status": "success",
    "seconds": 6.863
   },
   "extract_companyfacts[7]": {
    "status": "success",
    "seconds": 6.675
   },
   "extract_companyfacts[8]": {
    "status": "success",
    "seconds": 6.66
   },
   "extract_companyfacts[9]": {
    "status": "success",
    "seconds": 6.404
   }
  },
  "changed_ciks": 500,
  "requests": 1000,
  "retries": 0,
  "http_429": 0,
  "row_counts": {
   "metrics": 12,
   "coverage": 6000,
   "companies": 500,
   "fact_rows": 1153542,
   "financials": 422565,
   "state_rows": 500,
   "company_names": 938,
   "latest_annual": 5397,
   "company_quarterly": 31519,
   "financials_history": 1225383
  },
  "publish_id": 2,
  "error": null,
  "dbt": {
   "tests": {
    "fail": 0,
    "pass": 103,
    "warn": 1,
    "error": 0,
    "skipped": 0
   },
   "unit_tests": {
    "fail": 0,
    "pass": 5,
    "error": 0,
    "skipped": 0
   },
   "models_total": 23,
   "elapsed_seconds": 30.5
  },
  "airflow_dag_run_state": "success",
  "airflow_task_instances": [
   {
    "task_id": "detect_new_filings",
    "map_index": -1,
    "state": "success",
    "tries": 1,
    "seconds": 74.6
   },
   {
    "task_id": "changes_found",
    "map_index": -1,
    "state": "success",
    "tries": 1,
    "seconds": 0.1
   },
   {
    "task_id": "extract_companyfacts",
    "map_index": 4,
    "state": "success",
    "tries": 1,
    "seconds": 7.3
   },
   {
    "task_id": "extract_companyfacts",
    "map_index": 7,
    "state": "success",
    "tries": 1,
    "seconds": 6.8
   },
   {
    "task_id": "extract_companyfacts",
    "map_index": 3,
    "state": "success",
    "tries": 1,
    "seconds": 6.9
   },
   {
    "task_id": "extract_companyfacts",
    "map_index": 0,
    "state": "success",
    "tries": 1,
    "seconds": 6.8
   },
   {
    "task_id": "extract_companyfacts",
    "map_index": 6,
    "state": "success",
    "tries": 1,
    "seconds": 7.1
   },
   {
    "task_id": "extract_companyfacts",
    "map_index": 9,
    "state": "success",
    "tries": 1,
    "seconds": 6.6
   },
   {
    "task_id": "extract_companyfacts",
    "map_index": 2,
    "state": "success",
    "tries": 1,
    "seconds": 6.9
   },
   {
    "task_id": "extract_companyfacts",
    "map_index": 8,
    "state": "success",
    "tries": 1,
    "seconds": 6.8
   },
   {
    "task_id": "extract_companyfacts",
    "map_index": 5,
    "state": "success",
    "tries": 1,
    "seconds": 7.1
   },
   {
    "task_id": "extract_companyfacts",
    "map_index": 1,
    "state": "success",
    "tries": 1,
    "seconds": 1.1
   },
   {
    "task_id": "flatten_to_parquet",
    "map_index": -1,
    "state": "success",
    "tries": 1,
    "seconds": 53.1
   },
   {
    "task_id": "load_warehouse",
    "map_index": -1,
    "state": "success",
    "tries": 1,
    "seconds": 2.9
   },
   {
    "task_id": "dbt_build",
    "map_index": -1,
    "state": "success",
    "tries": 1,
    "seconds": 44.6
   },
   {
    "task_id": "coverage_report",
    "map_index": -1,
    "state": "success",
    "tries": 1,
    "seconds": 1.4
   },
   {
    "task_id": "publish",
    "map_index": -1,
    "state": "success",
    "tries": 1,
    "seconds": 40.4
   },
   {
    "task_id": "record_run",
    "map_index": -1,
    "state": "success",
    "tries": 1,
    "seconds": 1.0
   }
  ]
 },
 "daily_run": {
  "run_id": "manual__2026-11-14T03:46:20.156659+00:00",
  "logical_date": "2026-11-14",
  "mode": "daily",
  "warehouse": "duckdb",
  "status": "no_new_filings",
  "started_at": "2026-11-14 03:46:23.811157+00:00",
  "finished_at": "2026-11-14 03:47:36.858057+00:00",
  "wall_seconds": 73.0,
  "task_timings": {
   "record_run": {
    "status": "success",
    "seconds": 0.38
   },
   "detect_new_filings": {
    "status": "success",
    "seconds": 67.846
   }
  },
  "changed_ciks": 0,
  "requests": 500,
  "retries": 0,
  "http_429": 0,
  "row_counts": {},
  "publish_id": null,
  "error": null,
  "dbt": null,
  "airflow_dag_run_state": "success",
  "airflow_task_instances": [
   {
    "task_id": "detect_new_filings",
    "map_index": -1,
    "state": "success",
    "tries": 1,
    "seconds": 69.0
   },
   {
    "task_id": "changes_found",
    "map_index": -1,
    "state": "success",
    "tries": 1,
    "seconds": 0.2
   },
   {
    "task_id": "extract_companyfacts",
    "map_index": -1,
    "state": "skipped",
    "tries": 0,
    "seconds": 0.0
   },
   {
    "task_id": "flatten_to_parquet",
    "map_index": -1,
    "state": "skipped",
    "tries": 0,
    "seconds": 0.0
   },
   {
    "task_id": "load_war
```

### results/api_latency.json

commit `6458366e7e69` · dirty `True` · generated 2026-11-14T05:16:11+00:00 · command `make load`

```json
{
 "label": "local",
 "note": "Gatling on the build box against the compose e2e stack (nginx -> API -> Postgres, 5-company fixture); the anonymous rate limit was raised for the run so it measures serving latency, not the limiter. Repeated reads hit the Caffeine cache keyed by data version, as they would in production.",
 "target": "http://127.0.0.1:8082",
 "injection": {
  "ramp_seconds": 10,
  "users_per_second": 30.0,
  "steady_seconds": 60
 },
 "requests": 1955,
 "errors": 0,
 "mean_rps": 27.93,
 "latency_ms": {
  "min": 2.0,
  "mean": 7.0,
  "p50": 6.0,
  "p75": 9.0,
  "p95": 15.0,
  "p99": 27.0,
  "max": 367.0
 },
 "per_request_counts": {
  "compare": {
   "count": 206,
   "ok": 206,
   "ko": 0
  },
  "financials": {
   "count": 461,
   "ok": 461,
   "ko": 0
  },
  "financials as_of": {
   "count": 193,
   "ok": 193,
   "ko": 0
  },
  "profile": {
   "count": 408,
   "ok": 408,
   "ko": 0
  },
  "search": {
   "count": 486,
   "ok": 486,
   "ko": 0
  },
  "screener": {
   "count": 201,
   "ok": 201,
   "ko": 0
  }
 },
 "gatling_report": "apisimulation-20261114051425481"
}
```

### results/backfill.json

commit `efd28000b80f` · dirty `False` · generated 2026-12-31T00:24:38+00:00 · command `make reflatten DATE=2026-12-30`

```json
{
 "run_date": "2026-12-30",
 "companies": 500,
 "companyfacts_written": 500,
 "companyfacts_not_found": 0,
 "filings_seen": 18035,
 "fact_rows": 1158863,
 "values_rounded_to_6dp": 0,
 "raw_json_bytes": 1849905656,
 "raw_gzip_bytes_companyfacts": 127715099,
 "raw_gzip_bytes_submissions": 12653194,
 "parquet_bytes": {
  "facts": 7453156,
  "companies": 23178,
  "former_names": 12400,
  "filings": 231715
 },
 "parquet_bytes_total": 7720449,
 "wall_seconds": 155.6,
 "extract_seconds": 132.8,
 "flatten_seconds": 22.838,
 "requests": 1000,
 "retries": 0,
 "http_429": 0,
 "bytes_downloaded": 140368293,
 "max_requests_in_any_1s_window": 8,
 "rate_cap_per_second": 8.0,
 "s3_bucket": "secfin-data",
 "s3_endpoint": "none (local folder)",
 "extraction_measured_at": {
  "commit": "2e459b86b4dfff47639e9d60fc1d3040b74d7ffd",
  "generated_at_utc": "2026-12-31T00:19:19+00:00"
 },
 "note": "extraction figures (requests, bytes downloaded, extract_seconds) are from the SEC run in extraction_measured_at; flatten ran again from its saved files; wall_seconds is the sum of the two"
}
```

### results/coverage.json

commit `efd28000b80f` · dirty `False` · generated 2026-12-31T00:25:05+00:00 · command `make coverage`

```json
{
 "warehouse": "duckdb",
 "window": {
  "quarters": 12,
  "from": "2023Q4",
  "to": "2026Q3",
  "rule": "calendar quarter of (period_end - 45 days); window ends at the last calendar quarter whose end is at least 60 days before the newest filing"
 },
 "companies": 500,
 "universe_coverage_pct": 83.56,
 "company_quarters_present": 60165,
 "company_quarters_expected": 72000,
 "per_metric": [
  {
   "metric": "revenue",
   "coverage_pct": 93.62,
   "company_quarters_present": 5617,
   "company_quarters_expected": 6000,
   "derived_quarters": 1285,
   "companies_with_tag_switch": 284,
   "companies_with_no_quarters": 22
  },
  {
   "metric": "cost_of_revenue",
   "coverage_pct": 56.08,
   "company_quarters_present": 3365,
   "company_quarters_expected": 6000,
   "derived_quarters": 804,
   "companies_with_tag_switch": 151,
   "companies_with_no_quarters": 207
  },
  {
   "metric": "gross_profit",
   "coverage_pct": 57.53,
   "company_quarters_present": 3452,
   "company_quarters_expected": 6000,
   "derived_quarters": 1757,
   "companies_with_tag_switch": 0,
   "companies_with_no_quarters": 200
  },
  {
   "metric": "operating_income",
   "coverage_pct": 71.42,
   "company_quarters_present": 4285,
   "company_quarters_expected": 6000,
   "derived_quarters": 1005,
   "companies_with_tag_switch": 0,
   "companies_with_no_quarters": 126
  },
  {
   "metric": "net_income",
   "coverage_pct": 93.72,
   "company_quarters_present": 5623,
   "company_quarters_expected": 6000,
   "derived_quarters": 1288,
   "companies_with_tag_switch": 138,
   "companies_with_no_quarters": 22
  },
  {
   "metric": "eps_diluted",
   "coverage_pct": 68.55,
   "company_quarters_present": 4113,
   "company_quarters_expected": 6000,
   "derived_quarters": 0,
   "companies_with_tag_switch": 53,
   "companies_with_no_quarters": 41
  },
  {
   "metric": "total_assets",
   "coverage_pct": 93.98,
   "company_quarters_present": 5639,
   "company_quarters_expected": 6000,
   "derived_quarters": 0,
   "companies_with_tag_switch": 0,
   "companies_with_no_quarters": 19
  },
  {
   "metric": "total_liabilities",
   "coverage_pct": 93.35,
   "company_quarters_present": 5601,
   "company_quarters_expected": 6000,
   "derived_quarters": 1764,
   "companies_with_tag_switch": 0,
   "companies_with_no_quarters": 22
  },
  {
   "metric": "stockholders_equity",
   "coverage_pct": 93.25,
   "company_quarters_present": 5595,
   "company_quarters_expected": 6000,
   "derived_quarters": 0,
   "companies_with_tag_switch": 288,
   "companies_with_no_quarters": 26
  },
  {
   "metric": "liabilities_and_equity",
   "coverage_pct": 93.97,
   "company_quarters_present": 5638,
   "company_quarters_expected": 6000,
   "derived_quarters": 0,
   "companies_with_tag_switch": 0,
   "companies_with_no_quarters": 19
  },
  {
   "metric": "cash",
   "coverage_pct": 93.77,
   "company_quarters_present": 5626,
   "company_quarters_expected": 6000,
   "derived_quarters": 0,
   "companies_with_tag_switch": 121,
   "companies_with_no_quarters": 23
  },
  {
   "metric": "operating_cash_flow",
   "coverage_pct": 93.52,
   "company_quarters_present": 5611,
   "company_quarters_expected": 6000,
   "derived_quarters": 4082,
   "companies_with_tag_switch": 175,
   "companies_with_no_quarters": 23
  }
 ],
 "tag_switches": {
  "count": 1210,
  "examples": [
   {
    "ticker": "AAL",
    "metric": "cash",
    "tags_used": "CashAndCashEquivalentsAtCarryingValue, CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"
   },
   {
    "ticker": "ABG",
    "metric": "cash",
    "tags_used": "CashAndCashEquivalentsAtCarryingValue, CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"
   },
   {
    "ticker": "ABNB",
    "metric": "cash",
    "tags_used": "CashAndCashEquivalentsAtCarryingValue, CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"
   },
   {
    "ticker": "ADNT",
    "metric": "cash",
    "tags_used": "CashAndCashEquivalentsAtCarryingValue, CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"
   },
   {
    "ticker": "AJG",
    "metric": "cash",
    "tags_used": "CashAndCashEquivalentsAtCarryingValue, CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"
   },
   {
    "ticker": "AMP",
    "metric": "cash",
    "tags_used": "CashAndCashEquivalentsAtCarryingValue, CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"
   },
   {
    "ticker": "AMRZ",
    "metric": "cash",
    "tags_used": "CashAndCashEquivalentsAtCarryingValue, CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"
   },
   {
    "ticker": "AMTM",
    "metric": "cash",
    "tags_used": "CashAndCashEquivalentsAtCarryingValue, CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"
   },
   {
    "ticker": "ANDE",
    "metric": "cash",
    "tags_used": "CashAndCashEquivalentsAtCarryingValue, CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"
   },
   {
    "ticker": "APO",
    "metric": "cash",
    "tags_used": "CashAndCashEquivalentsAtCarryingValue, CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"
   },
   {
    "ticker": "ARW",
    "metric": "cash",
    "tags_used": "CashAndCashEquivalentsAtCarryingValue, CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"
   },
   {
    "ticker": "ATH-PA",
    "metric": "cash",
    "tags_used": "CashAndCashEquivalentsAtCarryingValue, CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"
   },
   {
    "ticker": "AXP",
    "metric": "cash",
    "tags_used": "CashAndCashEquivalentsAtCarryingValue, CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"
   },
   {
    "ticker": "BAC",
    "metric": "cash",
    "tags_used": "CashAndCashEquivalentsAtCarryingValue, CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"
   },
   {
    "ticker": "BEN",
    "metric": "cash",
    "tags_used": "CashAndCashEquivalentsAtCarryingValue, CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"
   },
   {
    "ticker": "BG",
    "metric": "cash",
```

### results/crosscheck.json

commit `47347321b81c` · dirty `False` · generated 2026-12-31T00:32:19+00:00 · command `make crosscheck`

```json
{
 "seed": 20261114,
 "pool_size": 305415,
 "sample_size": 100,
 "matches": 100,
 "mismatches": 0,
 "match_rate_pct": 100.0,
 "mismatch_reasons": {},
 "frames_requests": 96,
 "rows": "100 rows (see the file)",
 "client": {
  "requests": 96,
  "retries": 0,
  "http_429": 0,
  "bytes_downloaded": 11599771,
  "bytes_decoded": 56351015,
  "max_requests_in_any_1s_window": 7
 }
}
```

### results/dbt.json

commit `efd28000b80f` · dirty `False` · generated 2026-12-31T00:25:04+00:00 · command `make frozen-duckdb`

```json
{
 "target": "duckdb",
 "dbt_version": "1.12.6",
 "elapsed_seconds": 13.0,
 "models": {
  "success": 23
 },
 "models_total": 23,
 "seeds": {
  "success": 3
 },
 "snapshots": {
  "success": 1
 },
 "tests": {
  "pass": 105,
  "warn": 1,
  "fail": 0,
  "error": 0,
  "skipped": 0
 },
 "tests_total": 106,
 "unit_tests": {
  "pass": 5,
  "fail": 0,
  "error": 0,
  "skipped": 0
 },
 "unit_tests_total": 5,
 "not_passing": [
  {
   "node": "test.secfin.assert_assets_equal_liabilities_and_equity",
   "status": "warn",
   "failures": 217
  }
 ],
 "wall_seconds": 16.9,
 "exit_code": 0,
 "snapshot_second_run": {
  "snapshots": {
   "success": 1
  },
  "duplicate_test": {
   "pass": 1,
   "warn": 0,
   "fail": 0,
   "error": 0,
   "skipped": 0
  }
 },
 "snapshot_rows": 500,
 "snapshot_ciks": 500,
 "assets_identity": {
  "pairs": 36663,
  "within_0_5_pct": 36446,
  "pass_rate_pct": 99.41
 },
 "duckdb_path": "dev.duckdb"
}
```

### results/dbt_fixture.json

commit `19d298f6aae7` · dirty `False` · generated 2026-12-31T00:03:02+00:00 · command `make dbt-fixture`

```json
{
 "target": "ci",
 "dbt_version": "1.12.6",
 "elapsed_seconds": 2.0,
 "models": {
  "success": 23
 },
 "models_total": 23,
 "seeds": {
  "success": 3
 },
 "snapshots": {
  "success": 1
 },
 "tests": {
  "pass": 105,
  "warn": 1,
  "fail": 0,
  "error": 0,
  "skipped": 0
 },
 "tests_total": 106,
 "unit_tests": {
  "pass": 5,
  "fail": 0,
  "error": 0,
  "skipped": 0
 },
 "unit_tests_total": 5,
 "not_passing": [
  {
   "node": "test.secfin.assert_assets_equal_liabilities_and_equity",
   "status": "warn",
   "failures": 1
  }
 ],
 "wall_seconds": 5.3,
 "exit_code": 0,
 "snapshot_second_run": {
  "snapshots": {
   "success": 1
  },
  "duplicate_test": {
   "pass": 1,
   "warn": 0,
   "fail": 0,
   "error": 0,
   "skipped": 0
  }
 },
 "snapshot_rows": 5,
 "snapshot_ciks": 5,
 "assets_identity": {
  "pairs": 426,
  "within_0_5_pct": 425,
  "pass_rate_pct": 99.77
 },
 "duckdb_path": "ci.duckdb"
}
```

### results/publish_test.json

commit `ca8966ce6d16` · dirty `False` · generated 2026-11-14T06:34:33+00:00 · command `make publish-test`

```json
{
 "postgres": "testcontainers postgres:18.6",
 "warehouse": "fixture (ci.duckdb)",
 "kill_before_swap": {
  "signal": "SIGKILL",
  "hook": "PUBLISH_PAUSE_BEFORE_SWAP",
  "version_before": [
   "1",
   "5",
   "5279",
   "345027702001014.410000",
   "15849"
  ],
  "version_after_kill": [
   "1",
   "5",
   "5279",
   "345027702001014.410000",
   "15849"
  ],
  "publish_log_rows_before": 1,
  "publish_log_rows_after_kill": 1,
  "leftover_tables_dropped_on_rerun": 8,
  "rerun_publish_id": 2,
  "index_names_stable": true,
  "passed": true
 },
 "kill_in_swap": {
  "signal": "SIGKILL",
  "hook": "PUBLISH_PAUSE_IN_SWAP",
  "version_before": [
   "2",
   "4",
   "4236",
   "335355467000899.650000",
   "12667"
  ],
  "version_after_kill": [
   "2",
   "4",
   "4236",
   "335355467000899.650000",
   "12667"
  ],
  "publish_log_rows_before": 2,
  "publish_log_rows_after_kill": 2,
  "rerun_publish_id": 3,
  "passed": true
 },
 "concurrent_reads": {
  "reader_threads": 20,
  "reads_attempted": 2798,
  "reads_ok": 2798,
  "errors": 0,
  "distinct_versions_seen": 2,
  "reads_old_version": 2306,
  "reads_new_version": 492,
  "mixed_or_empty_reads": 0,
  "publish_seconds": 4.078,
  "swap_seconds": 0.711,
  "swap_lock_retries": 0,
  "read_latency_ms_p50": 26.18,
  "read_latency_ms_max": 781.23,
  "passed": true
 }
}
```

### results/publish_test_api.json

commit `ca8966ce6d16` · dirty `False` · generated 2026-11-14T06:37:03+00:00 · command `make publish-test-api`

```json
{
 "api": "http://127.0.0.1:8080",
 "signal": "SIGKILL",
 "hook": "PUBLISH_PAUSE_BEFORE_SWAP",
 "x_data_version_before": "4",
 "status_after_kill": 200,
 "x_data_version_after_kill": "4",
 "same_rows_after_kill": true,
 "rerun_publish_id": 5,
 "dropped_leftovers": 8,
 "x_data_version_after_rerun": "5",
 "passed": true
}
```

### results/tests.json

commit `6458366e7e69` · dirty `True` · generated 2026-11-14T05:42:14+00:00 · command `make tests-json`

```json
{
 "suites": {
  "pipeline_pytest": {
   "tests": 26,
   "failures": 0,
   "errors": 0,
   "skipped": 0,
   "passed": 26
  },
  "dbt_full_universe": {
   "target": "duckdb",
   "data_tests": {
    "pass": 98,
    "warn": 1,
    "fail": 0,
    "error": 0,
    "skipped": 0
   },
   "unit_tests": {
    "pass": 5,
    "fail": 0,
    "error": 0,
    "skipped": 0
   },
   "models": 21,
   "from": "results/dbt.json"
  },
  "dbt_fixture": {
   "target": "ci",
   "data_tests": {
    "pass": 103,
    "warn": 1,
    "fail": 0,
    "error": 0,
    "skipped": 0
   },
   "unit_tests": {
    "pass": 5,
    "fail": 0,
    "error": 0,
    "skipped": 0
   },
   "models": 23,
   "from": "results/dbt_fixture.json"
  },
  "api_mvn_verify": {
   "tests": 38,
   "failures": 0,
   "errors": 0,
   "skipped": 0,
   "passed": 38,
   "by_class": {
    "ArchitectureTest": 4,
    "ApiIntegrationTest": 11,
    "KeysetPagingProperties": 2,
    "OpenApiExportTest": 1,
    "ClientIpResolverTest": 6,
    "CursorCodecTest": 4,
    "WebSliceTest": 10
   }
  },
  "api_jacoco": {
   "lines_covered": 665,
   "lines_total": 723,
   "line_coverage_pct": 92.0
  },
  "web_unit_vitest": {
   "test_files": 5,
   "passed": 13,
   "failures": 0,
   "tests": 13
  },
  "e2e_cypress_axe": {
   "tests": 8,
   "failures": 0,
   "errors": 0,
   "skipped": 0,
   "passed": 8
  }
 },
 "missing": [],
 "note": "live SEC contract tests (marker live) and the load test are reported separately"
}
```

### results/universe.json

commit `a958d9a636ef` · dirty `False` · generated 2026-11-14T06:28:24+00:00 · command `make universe`

```json
{
 "count": 500,
 "frame": "CY2025",
 "listed_ciks_nyse_nasdaq": 6030,
 "frame_rows_per_tag": {
  "Revenues": 2261,
  "RevenueFromContractWithCustomerExcludingAssessedTax": 2715,
  "RevenueFromContractWithCustomerIncludingAssessedTax": 665,
  "SalesRevenueNet": 0
 },
 "revenue_tags_used": {
  "Revenues": 249,
  "RevenueFromContractWithCustomerExcludingAssessedTax": 231,
  "RevenueFromContractWithCustomerIncludingAssessedTax": 20,
  "SalesRevenueNet": 0
 },
 "smallest_revenue_in_universe": "8004200000",
 "client": {
  "requests": 5,
  "retries": 0,
  "http_429": 0,
  "bytes_downloaded": 352493,
  "bytes_decoded": 1386360,
  "max_requests_in_any_1s_window": 5
 },
 "universe_csv": "pipeline/universe/universe.csv",
 "date": "2026-11-14"
}
```

<!-- results:end -->

## 3. Screenshots (docs/screenshots/, taken by Cypress from the running app with real data)

| | |
|---|---|
| Search (typeahead) ![](docs/screenshots/01-search.png) | Company page ![](docs/screenshots/02-company.png) |
| As-of date: TSN FY2020 net income as known on 2020-12-01 ![](docs/screenshots/03-company-as-of.png) | Every reported version (restatement view) ![](docs/screenshots/04-restatement-history.png) |
| Compare ![](docs/screenshots/05-compare.png) | Screener ![](docs/screenshots/06-screener.png) |
| Pipeline status ![](docs/screenshots/07-pipeline-status.png) | API page ![](docs/screenshots/08-api.png) |
| Airflow: DAG runs (backfill, daily, injected failures) ![](docs/screenshots/09-airflow-runs.png) | Airflow: DAG ![](docs/screenshots/10-airflow-dag.png) |

Demo GIF (search → company → as-of change): [docs/demo.gif](docs/demo.gif).

## 4. What's left for you (Phase 7, in order; exact commands in BLOCKERS.md)

**7a BigQuery, then Snowflake (B-0, B-1; rewritten 2026-12-30)**
Follow [BLOCKERS.md](BLOCKERS.md) B-0 and B-1. The list below is the original 2026-11-14 one and is superseded.

**Original 7a list**
1. Start the Snowflake trial; copy the account identifier.
2. Create the key pair in `~/.snowflake/` on the build box.
3. Run `snowflake/setup.sql` in Snowsight with your public key.
4. Set `SNOWFLAKE_ACCOUNT` in `.env`.
5. `make load-warehouse dbt snowflake-load snowflake-dbt adapter-diff snowflake-cost` → `results/adapter_diff.json`,
   `results/snowflake_cost.json`. This code has never run against Snowflake; expect small fixes on the first run.

**7b AWS, DNS, GitHub, deploy (B-2)**
1. AWS: root MFA; `aws configure sso`.
2. `infra/bootstrap`: terraform.tfvars (github_owner, budget_email), `terraform apply`, migrate state into the new bucket.
3. GitHub: create the repo, environment `production`, variables AWS_REGION, AWS_DEPLOY_ROLE_ARN, APP_HOST, DATA_BUCKET,
   secret SEC_USER_AGENT.
4. `git push -u origin main` → CI runs for the first time (only YAML-checked locally); deploy pushes the images.
5. `infra/app`: backend.hcl + terraform.tfvars; apply the ACM certificate first (`-target`), add the validation CNAME.
6. Full app apply; set the three secret values with the CLI; force a new deployment; CNAME the app host to the ALB.
7. Run the deploy workflow (smoke test → `deploy_smoke.json`), then the first pipeline run on Fargate in backfill mode.
8. Check `curl -I https://sec.<domain>`; then `make results readme bullets`. `make infra-down` pauses the app stack.

## 5. Walkthrough: the architecture and the code, in plain English

### The idea in one minute
SEC publishes every listed company's financial statements as XBRL "facts". The raw data is messy, so the project has three
jobs: get the data reliably (pipeline), turn it into one trustworthy table with explicit rules (dbt), and serve it fast and
safely (Postgres, a Java API, an Angular app). The app never queries the warehouse: a publish step copies finished tables
into Postgres and swaps them in atomically.

### 1. Getting the data (pipeline/src/secfin_pipeline)
- `sec_client.py`: every request carries your User-Agent (never logged) and goes through a limiter that allows at most 8
  requests in any window of 1.05 s, shared by all threads. It retries 429/5xx with exponential backoff and jitter and
  honours Retry-After; a 403 says "check SEC_USER_AGENT".
- `universe.py`: the 500 largest NYSE/Nasdaq companies by revenue in SEC's CY2025 frames (reproducible from SEC data alone).
- `extract.py`: each day, fetch every company's filing list; a company is "changed" when its newest 10-K/10-Q accession
  differs from `pipeline.filing_state`. Changed companies get their full companyfacts JSON archived to S3 as exact bytes; an
  unchanged hash is skipped. State moves forward only after a successful publish, so a failed run is simply rerun.
- `flatten.py`: JSON → Parquet, one row per fact, values as exact decimals (never floats).
- `load.py`: Parquet → DuckDB (or Snowflake), idempotent per run date.

### 2. The rules (dbt/)
- Tag priority is data (`seeds/metric_tag_map.csv`): per company, metric and period, the best tag present wins.
- Periods come from start/end dates, never `fy`/`fp` (the probe showed those describe the filing).
- Quarters: a reported 3-month value if there is one; otherwise Q2 = H1 − Q1 and Q3 = 9M − H1; Q4 = FY − (Q1+Q2+Q3) for
  additive metrics (never EPS). Every derived value is computed "as of" each input's filing date (`macros/asof_combine.sql`),
  so the point-in-time view never sees a number before it was knowable.
- `fct_financials_history` keeps every version; `fct_financials` takes the latest filed, flags `restated`, and keeps
  `first_reported_value`. `dim_company` is SCD Type 2 from SEC's former names plus a dbt snapshot.
- Tests: uniqueness and relationships on every mart key; singular tests for the Tyson 10-K/A amendment, Meta's rename, Apple's
  52/53-week calendar, Q4 sums and no look-ahead; 5 unit tests on tiny inline fixtures.

### 3. Publishing safely (pipeline/src/secfin_pipeline/publish.py)
For each serving table: create `T__new` like `T`, COPY the rows in, check counts and checksums. Then one transaction locks all
tables (giving up after 200 ms, so a reader is never the deadlock victim), renames `T`→`T__old` and `T__new`→`T`, drops the
old tables, restores the index names and writes `publish_log`. The proof tests SIGKILL the publisher before the swap and
inside it, and run 20 readers throughout: readers see the old or the new version, never a mix, never an error.

### 4. Orchestration (airflow/)
A TaskFlow DAG: detect → (branch) → extract (mapped over batches of 50) → flatten → load → dbt → coverage → publish →
record_run, with retries (3, exponential) and a failure callback (webhook + `pipeline.runs`). In production it is not a 24/7
Airflow: EventBridge starts a Fargate task once a day that runs `run_once.sh` (`airflow dags test`, then exit).

### 5. The API (api/, Java 21, Spring Boot 4.1)
Controllers → services → repositories (enforced by ArchUnit), constructor injection, records for DTOs, explicit SQL with an
index behind every query. Keyset pagination with HMAC-signed cursors; ETags built from the data version, so a matching
`If-None-Match` gets a 304 before any query; a Caffeine cache keyed by data version; Bucket4j limits per IP or API key, with
the client IP taken from X-Forwarded-For only behind trusted proxies; RFC 9457 Problem Details for every error; virtual
threads; JSON logs with a request id; OpenAPI at /api/v1/openapi.json.

### 6. The web app (web/, Angular 22)
Standalone components and signals, Angular Material, RxJS. Types come only from the generated OpenAPI schema
(`make contract`). The search box uses debounceTime + distinctUntilChanged + switchMap so stale requests are cancelled. The
company page has KPI tiles, three charts (own Chart.js wrapper), a values table with footnotes, a restatement dialog, CSV
export and an as-of date picker.

### 7. Deployment (deploy/, infra/, .github/)
Multi-stage, non-root images pinned by digest. Terraform: a bootstrap stack (state, data bucket, ECR, GitHub OIDC role,
budget) and an app stack (VPC without NAT, ALB with ACM, one Fargate service running nginx + API, RDS, the scheduled pipeline,
Secrets Manager, logs). GitHub Actions deploys with OIDC; no AWS keys exist anywhere.

### Bugs found by running things (each recorded in DECISIONS.md)
- **Rate limiter (D-011):** the first limiter spaced *scheduled* start times; the timed test measured 9 requests in one
  second when a thread woke late. Now a sliding window over actual release times.
- **Probe vs spec (D-003, D-004):** Q4 *is* reported directly in older 10-Ks; Walmart's `Revenues` (total revenues) beat the
  ASC 606 tag (net sales) in all 60 shared periods, so the priority order changed.
- **Full-data dbt run (D-014 to D-019):** facts dated after their filing (dropped, counted); proxy statements and 8-Ks would
  have become the "latest" net income (periodic forms only now); one filing reporting the same quarter with two start dates
  (J.B. Hunt); a later filing mis-dating Q1 (ADI); companies that changed fiscal year end (ADM's two "FY2012"s, JCI, Deere);
  Deere re-dating the same quarter by a day.
- **Jinja scoping:** `loop.index0` inside a nested loop referred to the inner loop in the as-of macro.
- **Publish deadlock (D-022):** the concurrent-read proof made Postgres kill *readers* with DeadlockDetected; then out-of-order
  readers starved the swap. Fixed with lock-all-first, a 200 ms lock timeout and a canonical table order.
- **Unrecorded failures (D-025):** the injected-failure demo retried correctly but left no `pipeline.runs` row, because the row
  was created after the point of failure.
- **API contract (D-027, D-031):** Spring's built-in problem handler hid our `code` and field list; springdoc published camelCase
  names while the API served snake_case, so generated TypeScript types would have been wrong.
- **Frontend (D-032, D-034):** the `/api` page route collided with the `/api` proxy; axe found value buttons whose accessible
  name did not match their visible text; screen-reader text inside a wide table widened the whole page (absolute positioning
  escaped the scroll container); a browser-cached response bypassed a Cypress stub.
- **Same-date data loss (D-042):** a daily run on the same date as a backfill overwrote the backfill's Parquet partition
  with only the companies it extracted; dbt's AAPL test caught it before anything was published. Partitions now merge.
- **Containers and Terraform (D-035 to D-037):** the smoke test caught a web image without /readyz; trivy could not follow a
  `for_each` keyed on a local map; the API logged exception messages although the decision said class only (now tested).
- **Review findings (D-041):** nginx dropped HSTS and X-Frame-Options in locations with their own headers; the kill test did
  not check the API; `make results` would have stamped a new commit on old Airflow runs.

### What to be able to explain in an interview
See the "Interview notes" under each phase in [PROGRESS.md](PROGRESS.md), and SPEC.md section 17.
