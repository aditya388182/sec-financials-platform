# PROGRESS.md

If context is lost: re-read this file, then SPEC.md section 15, then continue with "Next".

The "Check output" under each phase is a historical snapshot copied from the command output at that time (some figures
were later superseded, e.g. test counts grew). The current numbers are only those in `results/*.json` (README table,
DONE.md section 2), all regenerated in Phase 8.

## Phase 0: versions, scaffolding and the SEC probe (done)
**Done**
- Toolchain installed by `scripts/install_toolchain.sh` (sha256-verified downloads). Installed versions (from the tools themselves):
  - `java -version`: openjdk version "21.0.13" 2026-10-20 LTS (Temurin-21.0.13+9)
  - `node --version`: v24.22.1; `npm --version`: 11.19.1
  - `uv --version`: uv 0.13.6; Python 3.12.16 (uv-managed)
  - `terraform version`: Terraform v1.17.1
  - `tflint --version`: TFLint version 0.65.0
  - `trivy --version`: Version: 0.76.1
  - `docker --version`: Docker version 29.9.3; Compose v5.7.1 (preinstalled)
  - `psql --version`: 16.15 (Ubuntu client; the server image is 18.6)
  - Cypress system libraries (libgtk-3, libgbm, libnss3, libasound2t64, xvfb, …) installed with apt.
- VERSIONS.md: every pin with its release date and source; base images pinned by digest.
- Repo layout from SPEC section 4 scaffolded; Makefile with `help`; `.env.example`; `.gitignore`.
- SEC probe: `scripts/probe.py` → `docs/probe_evidence.md` (generated) → PROBE.md (answers to all 8 questions).
- Spec changes from the probe: DECISIONS D-003 (direct Q4 exists in older 10-Ks), D-004 (`Revenues` first in revenue
  priority), D-005 (formerNames normalization), D-006 (cash flow not always YTD-only). SPEC.md updated.

**Check output**
- `make probe` → `wrote docs/probe_evidence.md; requests=69 max_in_1s=8`
- PROBE.md answers Q1–Q8 with URLs and JSON excerpts; 10-K/A company: TSN.

**Interview notes (Phase 0)**
- Why `fy`/`fp` can't be used for periods (one filing labels three fiscal years `fy: 2026`).
- Why the rate limiter is a capacity-1 token bucket (no burst can exceed 8 in any second).
- What `frame` is (SEC's calendar-aligned pick for a period), and why it labels AAPL's 52/53-week quarters with calendar quarters.
- Why `Revenues` beats the ASC 606 tag (WMT total revenues vs net sales).

**Next:** Phase 1: SEC client tests, universe, extract, flatten, backfill, fixture.

## Phase 1: SEC client, universe, extract and flatten (done)
**Done**
- `secfin_pipeline`: `sec_client` (httpx, gzip, 8/s sliding-window limiter shared by threads, Retry-After, 5 attempts,
  JSON request logs without the User-Agent), `universe`, `extract` (detect + companyfacts, hash skip), `flatten`
  (pyarrow, DECIMAL(38,6)), `storage` (moto/S3 + local mirror), `state` (Flyway-owned tables), `steps`, `cli`.
- Flyway migration `V1__pipeline_state.sql` (filing_state, runs) in the API's migration folder; compose runs it with the
  Flyway CLI image (D-010).
- `make universe` → 500 companies, frame CY2025. Full backfill → moto S3 + local Parquet. Fixture built from it.
- **Bug found by running the tests:** the first rate limiter let 9 requests through in one second under thread jitter
  (D-011). Fixed and the backfill rerun.

**Check output**
- `make test-pipeline`: `20 passed, 2 deselected` (the 2 deselected are the `live` tests; `make test-live`: `2 passed`).
- `results/universe.json`: count 500, frame CY2025, revenue tags used: Revenues 249,
  RevenueFromContractWithCustomerExcludingAssessedTax 231, …IncludingAssessedTax 20, SalesRevenueNet 0.
- `results/backfill.json`: 500 companies, 1,153,542 fact rows, 18,090 periodic filings seen, 1,000 requests,
  0 retries, 0 × 429, **max_requests_in_any_1s_window = 8**, wall 195.2 s, 1,842,134,958 bytes of JSON → 127,143,390 bytes gzipped raw → 7,695,724 bytes of Parquet.

**Interview notes (Phase 1)**
- Why a sliding window over actual send times instead of spacing scheduled times (the 9-in-a-second bug).
- What makes extract idempotent: keys per logical date, deterministic gzip (mtime=0), sorted Parquet output,
  state moved only in record_run after publish.
- Hash skip: sha256 of the decoded companyfacts bytes vs `pipeline.filing_state.companyfacts_sha256`.
- Why values are parsed with `parse_float=Decimal` and stored as DECIMAL(38,6).

**Next:** Phase 2: dbt on DuckDB (load, models, seeds, snapshot, tests, unit tests), coverage, crosscheck.

## Phase 2: dbt on DuckDB (done)
**Done**
- `load.py`: DuckDB raw load, idempotent per run_date (and `--rebuild` from every Parquet, `--fixture`); Snowflake load
  written (PUT + COPY ... MATCH_BY_COLUMN_NAME), untested until Phase 7a.
- dbt project (one project, targets duckdb / ci / snowflake): 4 staging, 10 intermediate, 7 marts, 3 seeds, 1 snapshot,
  2 dispatch macros (`raw_col`, `date_from_parts`, both with DuckDB and Snowflake implementations), the `asof_combine` macro
  for point-in-time derivations, a generic multi-column unique test, 7 singular tests, 5 unit tests.
- `coverage.py` → `results/coverage.json`; `crosscheck.py` → `results/crosscheck.json`; `dbt_runner.py` → `results/dbt.json`.
- **Bugs and data quirks found by running on all 500 companies** (each recorded, none hidden): impossible dates (D-014),
  proxy/8-K facts (D-015), WMT net-sales Q4 (D-016), duplicate start dates and mis-dated YTD periods (D-017), fiscal year
  end changes (D-018), re-dated 52/53-week periods (D-019). Also a Jinja scoping bug (`loop.index0` inside a nested loop)
  in the as-of macro, and unit tests failing because dbt requires every fixture row to have the same columns.

**Check output**
- `make dbt` (full universe, DuckDB): `models_total 21, tests pass 98, warn 1, fail 0, error 0; unit tests pass 5;
  snapshot rows 500` (after a second snapshot run: no duplicates).
- `make dbt-fixture` (CI fixture): `tests pass 98, warn 1; unit tests 5 pass; snapshot rows 5`.
- Amendment (TSN), SCD2 (META) and 52/53-week (AAPL) singular tests: pass on both targets.
- `results/coverage.json`: universe coverage 83.72% of company-quarters (window 2023Q3-2026Q2); per metric from 56.08%
  (cost_of_revenue) to 94.1% (total_assets).
- `results/crosscheck.json`: 100 sampled values vs SEC frames: 100 matches, 0 mismatches (seed 20261114).
- The 1 warning is the Assets = Liabilities and Equity identity (severity warn by spec); pass rate in `results/dbt.json`.
- `make test-pipeline`: 23 passed.

**Interview notes (Phase 2)**
- Why "as of D" needs every derived version computed from inputs filed by D (`asof_combine`): no look-ahead.
- Why fiscal labels anchor on actual fiscal-year ends, and why a fiscal year is keyed by its end date (ADM's two FY2012s).
- Why Q4 can be reported directly (old 10-Ks), and why EPS is never differenced.
- Why only periodic forms (a DEF 14A would otherwise become the "latest" net income).
- Why the crosscheck is a test of selection logic, not of SEC.

**Next:** Phase 3: serving migrations, publish with atomic swap + proof tests, Airflow image/DAG, run_once.sh.

## Phase 3: serving, publish and Airflow (done; Airflow UI screenshot taken in Phase 5 with the screenshot tooling)
**Done**
- Flyway `V2__serving.sql`: companies, company_names, metrics, financials, financials_history, company_quarterly,
  latest_annual, coverage, publish_log, each index tied to an API query. dbt marts `mart_companies`, `mart_latest_annual`.
- `publish.py`: leftovers dropped, `T__new (LIKE T INCLUDING ALL)`, CSV COPY, count + checksum verification, one swap
  transaction (lock all, rename, drop old, restore Flyway index names, publish_log), test hooks.
- Proof tests (`make publish-test`) against Testcontainers Postgres.
- **Bug found by the concurrent-read proof:** reader deadlocks with the table-by-table swap; then swap starvation with
  out-of-order readers. Fixed by locking all tables up front with a 200 ms lock_timeout (below deadlock_timeout) and a
  canonical table order (D-022).
- Airflow: image (`airflow/Dockerfile`: Airflow 3.3.2 + constraints, dbt in /opt/dbt-venv), DAG `sec_financials_daily`
  (mapping, branch short-circuit, retries 3 with exponential backoff, failure callback + webhook), `run_once.sh`, compose
  services (api-server on 127.0.0.1:8088, scheduler, dag-processor, LocalExecutor), `seed` service (fixture published).
- **Bug found by the failure demo:** a failure before the run row existed was never recorded (D-025). Fixed.

**Check output**
- `make publish-test`: `3 passed` (3 consecutive runs). `results/publish_test.json`: kill before swap and kill in swap both keep
  the previous version (rows, checksums, publish_log unchanged), rerun drops leftovers and publishes; concurrent reads:
  20 threads, 2,335 reads, 0 errors, 2 versions seen, 0 mixed or empty, swap 0.638 s.
- `make run-once DATE=2026-11-14 CONF='{"backfill": true}'` (production image): exit 0, DagRun `success`, pipeline.runs row
  (500 CIKs, 1,000 requests, 1,153,542 facts, publish_id 2).
- `make run-daily`: DagRun success via the scheduler, branch skipped extract..publish, record_run `no_new_filings` (500 requests).
- Injected failure (`CONF='{"inject_failure": "detect_new_filings"}'`): tries at 03:59:47, 04:01:37, 04:04:50 and a 4th, then
  `failed`; downstream `upstream_failed`; pipeline.runs `failed` with the error.
- `results/airflow_run.json` from pipeline.runs + Airflow's task_instance table.

**Interview notes (Phase 3)**
- Why `LIKE ... INCLUDING ALL`, why one transaction, what the kill tests prove, why index names must be restored.
- The deadlock: readers lock tables in query order; the swap must never wait while holding locks longer than deadlock_timeout.
- Why `dags test` in a scheduled Fargate task instead of a 24/7 scheduler (cost), and what you lose (always-on UI).

## Phase 4: Spring Boot API (done)
**Done**
- Java 21, Spring Boot 4.1.2: controllers (web) -> services -> repositories (JdbcClient with explicit SQL; Spring Data JDBC
  for app.api_keys), records for DTOs, constructor injection only (ArchUnit), Flyway V3 (app.api_keys).
- Every endpoint in SPEC 9; keyset cursors signed with HMAC (D-029); ETag interceptor (304 before any query); Caffeine cache
  keyed by data version; Bucket4j limits in Caffeine; trusted-proxy client IP; Problem Details everywhere (D-027); virtual
  threads; ECS JSON logs with request_id; Actuator probes (readiness includes db) and Prometheus; springdoc at
  /api/v1/openapi.json and /api/docs.

**Check output**
- `./mvnw verify`: 37 tests, 0 failures, 0 errors (ArchitectureTest 4, ApiIntegrationTest 11 on Testcontainers,
  KeysetPagingProperties 2 jqwik properties x 60 tries, ClientIpResolverTest 6, CursorCodecTest 4, WebSliceTest 10).
  JaCoCo line coverage 625/683 = 91.5%.
- Curl walkthrough (`docs/api_walkthrough.txt`): search; TSN FY2020 net income as_of 2020-12-01 = 2,140,000,000 (10-K,
  not restated) and as_of 2021-03-01 = 2,061,000,000 (10-K/A, restated); ETag 304; 429 with Retry-After after 60 requests;
  400 Problem for a tampered cursor.

**Interview notes (Phase 4)**
- ETag from the data version: 304 without a query; why not ShallowEtagHeaderFilter.
- Keyset vs OFFSET; what the jqwik property checks (DB order, duplicate names/values, random page sizes).
- Trusted proxy IP resolution (rightmost untrusted hop); what breaks with two API tasks (in-memory buckets).
- Why cursors are signed; why only key hashes are stored.

**Next:** Phase 5: Angular frontend (six pages, generated types, interceptor, unit tests, Cypress + axe, screenshots).

## Phase 5: Angular frontend (done)
**Done**
- Angular 22.2.4, standalone components and signals, Angular Material 3, RxJS, strict TypeScript (no `any`, ESLint enforced),
  six pages (search, company, compare, screener, pipeline status, API at /developers), generated API types only
  (`make contract`), interceptor (X-API-Key + Problem Details to a snackbar, incl. the 429 retry time), own Chart.js wrapper,
  CSV export, as-of date picker, restatement history dialog, loading/empty/error states on every page.
- Bugs found by running things: springdoc camelCase vs snake_case JSON (D-031), `/api` route collision (D-032), axe
  label-content-name-mismatch and page overflow (D-034), a cached response bypassing a Cypress stub (D-033).

**Check output**
- `make lint-web`: "All files pass linting", `tsc` clean.
- `make test-web`: 5 files, 13 tests passed.
- `make e2e-dev` (Cypress 15.21.1 + cypress-axe, ng serve + local API on the full 500-company publish): 8 passing, 0 failing;
  every page checked with axe, 0 serious or critical violations.
- Screenshots (`make screenshots`): docs/screenshots/01-search ... 08-api, plus 09-airflow-runs and 10-airflow-dag
  (the Phase 3 Airflow UI evidence).

**Interview notes (Phase 5)**
- How debounceTime + distinctUntilChanged + switchMap cancel stale requests (and the unit test that proves it).
- Why API types are generated, and why the spec had to be fixed to match the JSON.
- What the as-of picker does end to end (history table, filed <= D).

**Next:** Phase 6: Dockerfiles, compose (api, web), make dev/test/lint/e2e, CI/deploy workflows, Gatling, Terraform.

## Phase 6: containers, CI, load test and Terraform (done; a green CI run needs a push: BLOCKERS B-2)
**Done**
- Dockerfiles: `api/Dockerfile` (Maven + cached .m2 -> Temurin JRE 21, uid 10001, readiness healthcheck without curl),
  `web/Dockerfile` (Node build -> nginx-unprivileged, SPA fallback, /api proxy, security headers incl. CSP, long cache for
  hashed assets, /readyz), `airflow/Dockerfile` (Phase 3). All base images pinned by digest.
- Compose: `deploy/compose.dev.yml` (postgres, moto, migrate, seed, api, web, Airflow profile), `deploy/compose.e2e.yml`.
- Make: dev, dev-down, images, test, lint, e2e, load, infra-validate, tests-json, contract, screenshots, snowflake-*.
- `.github/workflows/ci.yml` (pipeline, api, web, e2e, infra, images, nightly live contract) and `deploy.yml` (OIDC,
  ECR push by SHA, task definition revisions, service update, smoke test, run-pipeline-once).
- Gatling simulation (Java DSL, `api/src/gatling`) and `scripts/load_result.py`.
- Terraform: `infra/bootstrap` (state/data/log buckets, ECR, OIDC, deploy role, budget) and `infra/app` with modules
  network, alb, ecs_web, rds, pipeline_schedule. `run_once.sh` builds DSNs from the RDS secret on Fargate (proven locally
  with only PGHOST/PGUSER/PGPASSWORD: DagRun success).
- Phase 7a groundwork: `snowflake/setup.sql`, `scripts/adapter_diff.py`, `scripts/snowflake_cost.py` (never run: no account).
- Bugs found: the smoke test caught a web image without /readyz; a compose edit had duplicated services inside depends_on
  (YAML error found by running run_once); trivy false positives from for_each over a local map; the API logged exception
  messages although D-027 said class only (now enforced by a test).

**Check output**
- `make lint`: ruff "All checks passed!", "All files pass linting.", terraform fmt ok, validate ok (both stacks),
  tflint ok (7 roots/modules), trivy "0 failures" (`docs/infra_validate.txt`).
- `make test`: dbt fixture 103 pass / 1 warn, unit tests 5 pass; pytest 26 passed; mvnw verify 38 tests, 0 failures,
  JaCoCo 92.0%; web 13 passed.
- `make e2e` (compose stack, nginx + CSP): 8 passing, 0 failing, axe clean.
- `results/api_latency.json` (local): 1,955 requests, 0 errors, 27.93 rps, p50 6 ms, p95 15 ms, p99 27 ms.
- `results/tests.json`: every suite present (missing: []).
- Images build (api, web, pipeline) for linux/amd64.

**Interview notes (Phase 6)**
- Why nginx and the API share a task, and why the ports differ; why /actuator is not routed.
- OIDC: the trust policy's `sub` condition (repo + environment), and why no AWS keys exist anywhere.
- Why no NAT gateway, and what protects the tasks (SG ingress only from the ALB; egress 443).
- Why a scheduled Fargate task runs `airflow dags test` once a day instead of MWAA.

**Next:** Phase 8 (evidence and finish): README, make results/readme/bullets, regenerate results on a clean commit,
review subagent against "Done means", DONE.md. Phase 7 is yours (BLOCKERS.md).

## Third warehouse target and frozen input (2026-12-30, branch feat/frozen-input-bigquery)
Done: local-folder lake; frozen input with checksums; Snowflake loader review (D-046); BigQuery loader, dbt target and
macros (D-047, D-048); three-way adapter diff with row digests; cost comparison script (D-049).
Check output (offline, fixture only): dbt on DuckDB 105 pass / 1 warn, 5 unit tests; pytest against a local Postgres 16,
32 passed and 1 skipped (compose API test); ruff clean; all models and tests compile for BigQuery and Snowflake.
Rebuild (same day): the first run flattened 0 facts (local prefix listing, D-051); fixed with a test and volume
guards. From the saved raw files: 500 companies, 1,158,863 facts, dbt 105 pass / 1 warn, 5 unit tests; differences from
2026-11-14 explained in D-052.
PR #1 e2e failure: three timing faults in the tests, all also on main (D-053).
Check: Cypress 20/20 in 10 runs in a row with retries off, against `ng serve` and a local API (not the nginx stack).
Not done: nothing has run on BigQuery or Snowflake; API, web, e2e and container
checks were not rerun here (no Docker), so CI is their check.

Interview notes: why every warehouse loads one checksummed input; why sums are not enough to compare tables; why the
sandbox forced load jobs, a rebuilt snapshot and integer-range partitions; why NULL ordering can change results.
