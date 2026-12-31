# DECISIONS.md

Every judgement call, with its reason. Spec changes say what changed in SPEC.md.

## D-001 Version cutoff and choices (Phase 0)
Versions released on or before 2026-10-31 (14 days before the 2026-11-14 build). Where a newer release existed
(Airflow 3.4.0, Bucket4j 8.22.0, PostgreSQL 18.7, Node 24.22.3), the previous one was pinned. Node 24 LTS was
chosen over Node 26 LTS: Angular 22 supports both, Node 24 has been LTS for a year and the Cypress and Angular
tooling is most exercised on it. The installer replaced the preinstalled Node 24.22.3 with 24.22.1 so the box
matches the pin.

## D-002 `fy`/`fp` are filing attributes; periods come from start/end only (Phase 0, confirms spec)
PROBE.md Q2: 0 of 74 AAPL filings carry more than one (fy, fp) pair, while one 10-K holds three fiscal years of revenue
all labelled `fy: 2026`. No model reads `fy`/`fp` to determine a period.

## D-003 Q4 can be reported directly (Phase 0, spec changed)
The spec expected "Q4 is never reported directly". PROBE.md Q4 shows 10-Ks filed up to 2020 contain 3-month facts
ending on the fiscal year end (the old selected-quarterly-data note, Reg S-K Item 302(a), removed in 2021), and TSN's
2021 10-K/A has a direct Q4. **Rule:** `int_quarters` uses a direct 3-month fact for any quarter, Q4 included
(`derived = false`), and derives Q4 = FY − (Q1 + Q2 + Q3) only when no direct Q4 exists. The exact-sum test
(Q1 + Q2 + Q3 + Q4 = FY) is applied to derived Q4 only, because a direct Q4 is SEC data we do not adjust.
SPEC 5.4 (Q4 expectation) and 6.6 (`int_quarters`) updated.

## D-004 Revenue tag priority: `Revenues` first (Phase 0, spec changed)
The draft put `RevenueFromContractWithCustomerExcludingAssessedTax` first. PROBE.md Q6: where a company reports both,
AAPL, META and TSN have identical values in every shared period, but for WMT `Revenues` is larger in all 60 shared
periods (`Revenues` = total revenues including membership income; the ASC 606 element = net sales only).
`Revenues` is the total element in the us-gaap taxonomy, so it goes first:
`Revenues` → `RevenueFromContractWithCustomerExcludingAssessedTax` → `RevenueFromContractWithCustomerIncludingAssessedTax`
→ `SalesRevenueNet`. SPEC 6.4 table updated. This was decided from probe evidence, before any test existed.

## D-005 SCD2 history from formerNames needs normalization (Phase 0)
PROBE.md Q7: windows overlap (AAPL) and the current name can be listed as a former name (WMT). Rule in
`dim_company`: sort former names by `to`; each version is valid from the previous version's `to` (the first from its
own `from`) to its own `to`; consecutive versions with the same name (case-sensitive) are merged; the current row
starts at the last former name's `to`. The windows are then contiguous and never overlap. Dates are the UTC date of
SEC's timestamp.

## D-006 Cash flow in 10-Qs is not always YTD-only (Phase 0, no rule change)
PROBE.md Q3: AAPL, WMT, META and TSN report operating cash flow YTD only in Q2/Q3; MSFT reports both 3-month and YTD.
The `int_quarters` rule (direct quarter fact first, YTD differencing otherwise) already covers both, so nothing changes.

## D-007 10-K/A company for the amendment test: TSN (Phase 0)
The probe checked a fixed list of large filers for a recent 10-K/A and picked the one whose amendment changed the most
metric-map facts: Tyson Foods (CIK 100493), 10-K/A 0000100493-21-000009 filed 2021-02-11. Example: FY2020 net income
2,140,000,000 (10-K) → 2,061,000,000 (10-K/A). The first hit in the list (PARA, CIK 1826011) was rejected by this
rule: its amendment changed few metric facts, and it is a small company unlikely to be in the universe.

## D-008 DuckDB 1.5.6, not 2.0.0 (Phase 0)
DuckDB 2.0.0 was released 2026-10-21 (inside the window), but it is a new major and dbt-duckdb 1.11.1 only declares
`duckdb>=1.0.0`, without a tested 2.x. 1.5.6 is the last 1.x release. Revisit after dbt-duckdb announces 2.x support.

## D-009 Pipeline runtime versions follow Airflow's constraints (Phase 0)
`secfin_pipeline` is installed into the Airflow image with the constraints file. Pinning httpx, pyarrow, boto3 and
psycopg to exactly the constrained versions makes `uv.lock` (local, CI) and the image identical. dbt runs in its own
venv (`/opt/dbt-venv`) as the spec requires.

## D-010 State table lives in Flyway from Phase 1 (Phase 1 choice from the spec)
The spec allows a temporary SQL file in Phase 1 or the Flyway module from the start. The Flyway migrations are created
now in `api/src/main/resources/db/migration` (the final location). Pipeline tests apply them in version order to a
throwaway Postgres; compose runs them with the official Flyway CLI image (`migrate` service), and the API runs the same
files at startup. One source of truth from day one, nothing to move later.

## D-011 Rate limiter: sliding window over actual release times (Phase 1, bug found by a test)
The first limiter spaced *scheduled* start times 125 ms apart (a token bucket of capacity 1). The timed test
(`test_rate_limiter_timed_never_exceeds_8_per_second`, 8 threads, 48 requests, timestamps taken in the transport)
failed with **9 requests in one second**: when a sleeping thread wakes late, the gap to the next thread shrinks, so
scheduled spacing does not bound actual spacing. The limiter now keeps the last 8 *actual* release times and lets a
request go only when the oldest is at least 1.05 s old (1 s + 50 ms margin for release-to-send jitter). The observed
rate in `results/backfill.json` is measured at send time, not from the limiter's schedule. The Phase 0 probe ran on
the old limiter, so its "8 in any second" figure was measured from scheduled times; the backfill was rerun with the
fixed limiter and its figure is the trustworthy one.

## D-012 Raw layout for submissions, ticker choice, filings scope (Phase 1)
- companyfacts: `raw/date=D/CIK##########.json.gz` exactly as the spec says; submissions (needed for companies,
  former names and filings) go to `raw/date=D/submissions/CIK##########.json.gz`. Gzip uses `mtime=0` so reruns write
  identical bytes.
- `companies.ticker`/`exchange` = first entry of submissions `tickers`/`exchanges` (scalar columns added beside the
  `tickers[]`/`exchanges[]` lists so dbt never touches array types, which differ between DuckDB and Snowflake);
  the universe CSV ticker is the fallback when SEC lists none.
- `filings` keeps only 10-K, 10-Q, 10-K/A, 10-Q/A from `filings.recent` (filing links are built from the fact's
  accession, so older pages are not needed).
- Universe ticker for a CIK with several share classes = its first NYSE/Nasdaq row in SEC's file order.
- Values with more than 6 decimal places would be rounded (half-even) to fit DECIMAL(38,6) and counted
  (`values_rounded_to_6dp`); the backfill found 0.

## D-013 Fixture companies (Phase 1)
`data/fixtures/*.parquet` = the five probe companies (AAPL, MSFT, WMT, META, TSN) cut from the real 2026-11-14
backfill Parquet (`make fixture`). They cover every special test: 52/53-week (AAPL), June and January year ends (MSFT,
WMT), the rename (META) and the 10-K/A (TSN). `pipeline/fixtures/sec/` holds their recorded raw responses for respx.

## D-014 Facts whose period ends after they were filed are dropped (Phase 2, data contradicted a rule)
The no-look-ahead test (`period_end <= filed`) failed on the full data with 2 rows, both `CashAndCashEquivalentsAtCarryingValue`
facts dated 2012-12-31 in filings made in March and May 2012: impossible facts, i.e. SEC tagging errors. `stg_facts` drops
facts with `end > filed`; the count is reported (`mart_data_quality.facts_dropped_end_after_filed`, `results/coverage.json`).

## D-015 Only periodic financial-statement forms feed the financials (Phase 2)
companyfacts also carries facts from 8-K exhibits and proxy statements (DEF 14A pay-versus-performance tables report
net income), and from 20-F/40-F/6-K for foreign private issuers. With "latest filed wins", a proxy filed after the 10-K would
have become the served version, linking to a proxy. `int_facts_mapped` keeps only `10-K, 10-Q, 10-K/A, 10-Q/A, 10-KT,
10-QT, 10-KT/A, 10-QT/A` (dbt var `periodic_forms`). On the full data this excludes 36,162 staging facts. Consequence:
19 universe companies that file only 20-F/40-F/6-K have no financials; the coverage report lists each with the forms seen.
They were not removed from the universe (the universe rule is SEC data alone; no hand-picking).

## D-016 Q4 sum test applies to Q4 computed as FY - (Q1+Q2+Q3) (Phase 2)
A `derivation` column (`reported`, `ytd_difference`, `q4_from_fy`, `metric_formula`) records how each value was made.
The exact-sum test covers `q4_from_fy` only. Evidence for why: WMT FY2010-2012 Q4 revenue is a directly reported fact tagged
`SalesRevenueNet` (net sales, 115.6 B for FY2011 Q4) while Q1-Q3 and FY use `Revenues` (total revenues), because those were
the highest-priority tags present for each period. Gross profit derived per period (revenue - cost) inherits that, so its
quarters do not sum to the year. That is SEC's data under the per-period tag rule; it is visible through `tag_used`, and no
rule was changed to hide it.

## D-017 Conflicting start dates: keep the one reported by the most filings (Phase 2)
Two quirks broke uniqueness tests on the full data:
- one filing reports the same period end with two start dates (J.B. Hunt, CIK 728535, 2014 10-Q: Q2 2013 from 2013-04-01 =
  1,382,858,000 and from 2013-04-04 = 1,383,000,000; Jacobs, CIK 52988, FY2008 from 2007-09-27 and 2007-09-29);
- a later filing mis-dates an earlier YTD period (ADI, CIK 6281, 2012 10-K: FY2011 Q1 ending 2011-02-04 instead of
  2011-01-29), giving two candidate earlier periods for one YTD difference (61 cases in 15 companies).
Rule: per filing, metric, duration class and period end, keep the start reported by the most filings (then the earliest);
for YTD differencing, pair with the earlier period reported by the most filings (then first filed).

## D-018 Fiscal calendar anchors on actual fiscal year ends (Phase 2, spec rule refined)
SPEC 6.6 labels periods from the company's current `fiscalYearEnd` (MMDD) +/- 7 days. Companies that changed their year end
broke that: JCI (CIK 833444), Viatris (1792044), Deere (315189) and ADM (7084, June -> December in 2012) got two "Q1"s in
one fiscal year, and the Q4 sum test failed (45 cases). Rule now: anchors are the company's actual fiscal-year ends (ends of
its 350-380-day facts in annual reports; ends within 14 days are one year end), and the nominal MMDD +/- 7 days is used only
outside the observed range (current year, companies with no annual facts). A fiscal year is identified by its end date
(`fiscal_year_end_date`) in every key and derivation; the integer `fiscal_year` is the calendar year of (year end - 7 days),
so a 52/53-week year ending in the first days of January is the previous year's. Known limit: fiscal-year naming differs
between companies (Target calls the year ending January 2026 "fiscal 2025"; Walmart calls it "fiscal 2026"); this project
uses the year-end convention for all and documents it. ADM shows two fiscal years labelled FY2012 (June and December ends),
which is the truth of its transition.

## D-019 Canonical period end per fiscal period (Phase 2)
Deere's older filings date its 52/53-week periods by month end (2016-10-31), later filings by the actual day (2016-10-30).
Keyed on the exact period end, one fiscal quarter became two rows (37 company-years for revenue alone). `fct_financials_history`
now maps every version to a canonical period end per company, period type and fiscal period (the end used by the most recent
filing) and keeps the version's own `reported_period_end`. Grain stays company x metric x period_type x period_end.

## D-020 Coverage window (Phase 2)
"Quarters present out of the last 12": calendar quarter of (period_end - 45 days); the window ends at the latest calendar
quarter whose end is at least 60 days before the newest filing in the data (so every company has had time to file).
For the 2026-11-14 data that is 2023Q3-2026Q2.

## D-021 EPS is never derived by subtraction (Phase 2)
The spec limits Q4 = FY - sum to additive metrics; YTD differencing is limited the same way, because EPS for H1 minus EPS
for Q1 is not Q2 EPS (share counts differ). Quarterly EPS therefore comes only from directly reported 3-month facts.

## D-022 Publish swap: lock everything up front with a short lock_timeout; canonical table order (Phase 3, bug found by a test)
The concurrent-read proof (20 readers, each statement touching several serving tables) failed with `DeadlockDetected` in
the *readers*: the swap took ACCESS EXCLUSIVE locks table by table, a reader held one table while waiting for another the
swap already held, and Postgres aborted the reader. Changes:
1. The swap transaction starts with one `LOCK TABLE <all serving tables> IN ACCESS EXCLUSIVE MODE` under
   `SET LOCAL lock_timeout = '200ms'`, below Postgres's default `deadlock_timeout` (1 s). If a lock cycle forms, the swap
   times out and rolls back before any reader's deadlock check runs, so readers never fail; the swap retries with jitter
   (up to 50 attempts). This replaces the spec's `lock_timeout = '5s'`, 3 retries: with 5 s the deadlock detector fires first
   and kills a reader.
2. Postgres takes a statement's relation locks in the order the tables appear. A second run showed that with readers
   naming tables in a different order than the swap (financials before companies), almost every swap attempt formed a
   cycle and the swap starved (it yielded every time). Rule: multi-table statements reference serving tables in the
   canonical order of `publish.TABLES` (companies, company_names, metrics, financials, financials_history,
   company_quarterly, latest_annual, coverage). The API follows it; out-of-order readers can only delay a publish, never
   fail. Result: 3 consecutive runs pass; `results/publish_test.json` shows 0 reader errors and 0 swap retries.

## D-023 run_once.sh uses `airflow dags test` (Phase 3, SPEC 8.2 preferred option)
Proven locally with the production image (`make run-once DATE=2026-11-14 CONF='{"backfill": true}'`): exit 0, the DagRun is in
the metadata DB as `success` (visible in the UI history) and in `pipeline.runs` (500 CIKs, 1,000 requests, publish_id 2).
The fallback (standalone + trigger + poll) was not needed. Airflow 3.3.2 logged one "Task Instance not found ... Failed to
report terminal task state" for a mapped extract task while reporting a success the DB had already recorded; every task
instance ended `success`, so this is noise of the in-process supervisor in `dags test`. `run_once.sh` does not trust the
exit code alone: it also reads the DagRun state with `airflow dags list-runs` and exits 1 unless it is `success`.

## D-024 Local scheduler never runs on a schedule (Phase 3)
Compose sets `SECFIN_DAG_SCHEDULE=none` so the local scheduler only runs triggered runs (`make run-daily`, `make backfill`);
an unpaused DAG with a cron schedule would start a run for the latest interval on its own and hit SEC unasked. Production
uses EventBridge Scheduler + `run_once.sh`, not the scheduler. Extract batches run one at a time
(`max_active_tis_per_dagrun=1`) so mapped tasks never share or exceed the 8 req/s budget across processes.

## D-025 Failure records exist even when the first task fails (Phase 3, bug found by the failure demo)
The first injected-failure run (`inject_failure=detect_new_filings`) retried 3 times as configured but left no row in
`pipeline.runs`: the run row was created inside `detect_new_filings`, after the point of failure, so the failure callback's
UPDATE matched nothing. Every task wrapper and the callback now call `ensure_run` (insert if missing). The rerun recorded
`failed` with the error and `failed_try_4` in task_timings.

## D-026 API integration data = the real publisher's output, dumped (Phase 4)
SPEC 11 wants every endpoint tested against a database filled by the real publisher from the fixture. Running Python from the
Java build would make the API's CI job depend on uv, dbt and DuckDB, so `scripts/make_api_fixture.sh` runs the real
publisher against a throwaway Postgres with the fixture warehouse and dumps the serving schema as INSERTs to
`api/src/test/resources/db/serving_fixture.sql` (committed). The Testcontainers suite applies Flyway, loads the dump and
tests every endpoint. Regenerate with `make api-fixture` after any serving change.

## D-027 Problem Details through one handler (Phase 4)
Spring Boot's built-in `spring.mvc.problemdetails.enabled` handler answered standard exceptions (400 validation, 404 route)
before ours, without `code` or the field list. It is disabled; `ApiExceptionHandler` (highest precedence) renders every error,
including filter errors (rate limit, bad key) through the HandlerExceptionResolver. Server errors log the exception class only
and return a generic detail (the slice test checks that a secret in an exception message never reaches the client).

## D-028 Testcontainers images by digest only (Phase 4)
`DockerImageName` rejects `name:tag@sha256:...`; Java tests use `postgres@sha256:<digest of 18.6-alpine3.24>`.

## D-029 Keyset cursors are signed (Phase 4)
A cursor is base64url(version, kind, sort keys, HMAC-SHA256 first 12 bytes). Without the MAC a modified cursor would decode to
some other valid position instead of a 400. Production sets `SECFIN_CURSOR_SECRET` (Secrets Manager); without it a random
key per process is used, so cursors do not survive a restart (documented in the README).

## D-030 Cypress 15.21.1, not 16.x (Phase 5)
cypress-axe 1.7.0 (its latest release) declares `peerDependencies: cypress ^10 || ... || ^15`. Rather than forcing the peer
range with `--legacy-peer-deps`, Cypress is pinned to 15.21.1 (2026-08-25, the last 15.x).

## D-031 openapi-typescript runs from its own tool package (Phase 5)
openapi-typescript 7.13.0 (latest) declares a peer dependency on TypeScript 5; Angular 22.2 requires TypeScript 6.0.
`web/tools/contract/` has its own package.json and lockfile (openapi-typescript 7.13.0 + TypeScript 5.9.3); the app keeps
TypeScript 6.0.3. `make contract` exports the spec from the API (OpenApiExportTest), regenerates `schema.d.ts` and fails on a
diff. `OpenApiSchemaCustomizer` makes the spec match the real JSON (snake_case names, required properties, nullability),
found because springdoc published camelCase names while the API served snake_case.

## D-032 The API page lives at /developers (Phase 5, bug found by Cypress)
A SPA route `/api` collided with the `/api` proxy prefix (dev proxy and nginx), so the page returned the backend's 404.

## D-033 e2e runs with a higher anonymous rate limit (Phase 5)
The e2e flows make many requests from one IP, which would trip the 60/min limit and make the suite flaky. The e2e API runs with
`SECFIN_RATE_ANON=2000`; the 429 path is tested with a stubbed response (Cypress) and against the real limiter in the
WebSlice test and the curl walkthrough. The stubbed test uses a company no earlier test opened: responses are cacheable
(`max-age=60`), and a browser-cached response bypassed the stub (found when the test failed on a warm run).

## D-034 Accessibility fixes found by cypress-axe (Phase 5)
Value buttons in the company table had an aria-label that did not contain their visible "D"/"R" badge text
(`label-content-name-mismatch`, serious). The visible badges now stay in the name with screen-reader text " derived" /
" restated". Grid children got `min-width: 0` so wide tables scroll inside their card instead of widening the page.

## D-035 Two containers in one task: nginx listens on 8081 (Phase 6)
In one Fargate task both containers share a network namespace, so nginx (8081) and the API (8080) need different ports;
nginx proxies /api to 127.0.0.1:8080 (compose: api:8080). nginx answers /actuator with 404 and exposes exactly one
readiness passthrough, /readyz, for the ALB target-group health check (SPEC 12.4 "health check on readiness").
The ECS containers run with read-only root filesystems and small writable volumes (/tmp; nginx's rendered conf.d).

## D-036 Smoke test and its local proof (Phase 6)
`scripts/smoke_test.py` (standard library only) runs the five SPEC 12.3 checks. It was proven against the local compose
stack (`docs/smoke_local.json`: all 5 pass, 429 after 58 requests with a 60/min limit because the first checks used 2).
The run also caught that a stale web image had no /readyz (the check expects "UP", not just 200).
`results/deploy_smoke.json` is reserved for the real deployment (Phase 7b).

## D-037 Terraform choices (Phase 6)
- Public subnets do not map public IPs; each ECS task gets one (`assign_public_ip`), which keeps the trivy check for
  subnets meaningful and matches "no NAT gateway" (SPEC 3, decision 10).
- Task security groups live in the app root so RDS can reference them without a module cycle.
- The deploy role can pass only `secfin-*-task` and `secfin-ecs-execution` to ecs-tasks; it can update only the
  secfin-web service and run only the secfin-pipeline task definition. `ecr:GetAuthorizationToken`,
  `ecs:RegisterTaskDefinition`/`DescribeTaskDefinition` and `ec2:DescribeSecurityGroups` need `*` (no resource-level support).
- trivy findings that are deliberate are suppressed next to the resource with the reason (customer-managed KMS keys,
  public ALB, egress 443 without NAT, 1-day RDS backups per the spec, no deletion protection so the stack can be paused,
  Container Insights off for cost). trivy's static analysis could not follow `for_each` children keyed on a local map of
  bucket ids (false "no public access block" findings); the buckets now use one `for_each` resource that the children
  iterate over, which trivy resolves.
- Secrets Manager entries are created empty; values are set with the CLI (BLOCKERS.md), never in Terraform or its state.

## D-038 Load test is local, on the fixture, with the limiter raised (Phase 6)
`make load` runs Gatling against the e2e stack (nginx -> API -> Postgres, 5-company fixture) with the anonymous limit
raised, so it measures serving latency rather than the limiter; most reads hit the Caffeine cache keyed by data version.
`results/api_latency.json` is labelled local and says this; it is not an AWS number.

## D-039 Workflows were not run (Phase 6)
CI and deploy workflows are written with actions pinned by commit SHA and YAML-checked locally; downloading actionlint was
refused by the session's permission policy, and GitHub runs need a push (BLOCKERS.md B-2 step 4). They have not run.

## D-040 Universe regenerated on purpose in Phase 8 (Phase 8)
The universe is regenerated only on purpose. For the final evidence it was regenerated once (2026-11-14) so
`results/universe.json` comes from current code: same frame CY2025, same 500-company size, one change: Kenvue (KVUE, CIK
1944048) is no longer in SEC's ticker file and Tapestry (TPR, CIK 1116132) enters at rank 500; no revenue value changed.
`pipeline/universe/universe.csv` is that command's output, so it is excluded from the "dirty" check like `results/`.

## D-041 Fixes from the independent review against "Done means" (Phase 8)
A read-only review subagent compared the repo with SPEC section 16 and CLAUDE.md. Fixed:
- the kill-mid-publish proof did not check the API (SPEC 7.3): `tests/test_publish_api.py` (`make publish-test-api`) now
  SIGKILLs the publisher against the compose stack and asserts the API still answers 200 with the old X-Data-Version and the
  same rows, then moves to the new version after the rerun (`results/publish_test_api.json`);
- `make results` stamped a new commit on old Airflow runs: it now performs fresh runs (backfill, daily, injected failure)
  with the current image; `run_once.sh` reads the outcome of its own run from Airflow's "Marking run ..." line instead of
  the first run listed for that logical date (which could be an older one);
- nginx dropped server-level security headers in locations that add their own (HSTS, X-Frame-Options missing on /api and
  assets): every location now includes `security-headers.inc`; Swagger UI gets its own CSP; one Cache-Control per asset;
- SPEC.md now states the rules changed by evidence (limiter, swap locking, periodic forms, fiscal calendar, canonical
  period end); the live contract test is counted in tests.json; CI records Cypress videos; the README has the CI badge and
  says foreign private issuers count against coverage; the third resume bullet names Snowflake only once the adapter diff
  exists; PROGRESS marks per-phase numbers as historical snapshots.

## D-042 A second run on the same date merges into the date partition (Phase 8, data-loss bug found by running)
Testing the review fix for `run_once.sh` ran a daily DAG run on 2026-11-14, the logical date of an earlier full backfill. The
daily run flattened only the CIKs it extracted and wrote them to `parquet/<table>/date=2026-11-14/part-0.parquet`,
overwriting the backfill's full partition; the per-date load then replaced every company's rows with that partial set, and
dbt's AAPL calendar test failed because AAPL was gone (the run failed before publishing, so serving data was untouched).
In production this would happen whenever a manual "run pipeline once" lands on the same day as the scheduled run.
Fix: `flatten.write_parquet` merges into an existing date partition (keeps rows of CIKs this run did not extract, replaces
the rest; output sorted, so reruns stay byte-identical). Regression test:
`test_second_run_on_the_same_date_merges_instead_of_overwriting`.

## D-043 Only the current universe is served; departed companies are closed in the SCD2 dimension (Phase 8)
Regenerating the universe dropped Kenvue (D-040). The next Airflow run failed its `dim_company -> stg_companies` relationship
test: the check-strategy snapshot kept Kenvue as a current company forever, while its rows had disappeared from staging.
It also showed that a departed company's old Parquet partitions would keep it served indefinitely. Changes: every load writes
`raw.universe` from `universe.csv`; staging keeps only those CIKs; the snapshot uses `hard_deletes: invalidate`, so a
departed company's row is closed (valid_to set); the relationship test on `dim_company.cik` applies to current rows only,
since SCD2 history may outlive staging.

## D-044 The lake can be a local folder (2026-12-30)
The original build box is gone and this Mac has no Docker. `LAKE_BACKEND=local` uses `data/lake/` only (no S3, no moto);
`make backfill-extract-local` also skips Postgres (a backfill marks every CIK changed, so it needs no filing state).
Same code path otherwise, same 8 requests/s limiter. `results/backfill.json` records which was used (`s3_endpoint`).

## D-045 One frozen input for every warehouse (2026-12-30)
`data/frozen/<run_date>/` holds the run's four Parquet files, the universe CSV and a manifest of sha256 sums, committed
to git (public SEC data) so that losing a machine does not lose the input. DuckDB, BigQuery and Snowflake load it with
`secfin load --frozen`, which verifies the sums and writes the input's digest to `raw.input_manifest`; the adapter diff
refuses to compare warehouses whose digests differ. A frozen input is never overwritten. The universe is **not**
regenerated (D-040). Results that need Docker (publish proofs, Airflow, load test, e2e) keep their 2026-11-14 values and
commits; only backfill, dbt, coverage and cross-check move to the new input.

## D-046 Snowflake code reviewed against current documentation (2026-12-30, never run)
- `START` is a reserved word (docs.snowflake.com/en/sql-reference/reserved-keywords), and the loader created it
  unquoted: the first load would have failed. Columns are now quoted upper-case.
- COPY remembers loaded files, so DELETE-then-COPY of the same file could leave a date empty: `FORCE = TRUE`, stage
  cleared first and purged after.
- `USE_VECTORIZED_SCANNER = TRUE` so Parquet logical types (date, decimal) are always honoured.
- `load --rebuild` was ignored for Snowflake: old run dates survived. It now recreates the raw tables.
- The cost script wrote 0 credits while ACCOUNT_USAGE (hours late) had no rows; it now writes null.
- `.env` overrode `WAREHOUSE=snowflake` from make (scripts/with_env.sh); the caller's choice now wins.
- Suspending an already suspended warehouse is treated as harmless.

## D-047 BigQuery as a third target, within the free sandbox (2026-12-30, never run)
Limits from docs.cloud.google.com/bigquery/docs/sandbox: 10 GiB storage **lifetime** (not refunded by deleting), 1 TiB
of queries a month, tables and partitions expire after 60 days, no DML, no streaming, no billing account needed.
- Loads are load jobs with WRITE_TRUNCATE (free, not DML); no per-date delete, every load rebuilds `raw`.
- A second dbt snapshot is a MERGE (DML), so `snapshots.snap_companies` is dropped before each build and the
  snapshot-rerun check is recorded as not run. SCD2 history therefore does not accumulate on BigQuery.
- Dates span 2007 to 2027, so date partitions would expire at once: the cost test partitions by integer range on
  `fiscal_year`.
- Auth is `gcloud auth application-default login` (dbt `method: oauth`); no key file.
- dbt-bigquery has its own lock (`dbt/requirements-bigquery.lock`) so the pipeline image does not grow. The Airflow DAG
  does not offer BigQuery.
- Every rebuild spends lifetime storage quota; `results/bigquery_cost.json` records the bytes held.

## D-048 Dialect differences fixed in the models (2026-12-30)
New or extended dispatch macros: `raw_col`, `date_from_parts`, `add_days` (dbt.dateadd is a DATETIME on BigQuery),
`to_decimal` (BigQuery CAST takes no scale), `double_type`/`ratio`. Also: `dbt.type_string()` instead of `varchar`,
explicit `nulls last` (BigQuery sorts NULLs first), a `period_end` tie-breaker for the year-over-year `lag` (a company
that moved its year end has two rows for one fiscal quarter), the mean coverage rounded in decimal, a correlated
subquery in `mart_data_quality` rewritten as a join, and `within` (reserved) renamed in the coverage query.
Checked offline: on the fixture, every mart row is identical before and after on DuckDB, and identical under
BigQuery's and Snowflake's NULL ordering; all models and tests compile for both targets and parse with sqlglot.
Parsing is not execution: types and functions are only proven when the warehouses run.

## D-049 Adapter diff and cost comparison (2026-12-30)
Counts and sums cannot see values swapped between rows, so the diff also compares an order-independent sha256 digest of
every row of the eight served marts, between every configured pair. The cost comparison runs four query shapes: on
BigQuery against plain, partitioned, clustered and both copies of `fct_financials_history` (bytes processed and billed);
on Snowflake, elapsed time, bytes scanned and metered credits. At this size BigQuery's 10 MB billing minimum and small
tables may hide any benefit; the numbers are reported as measured.

## D-050 Deploy is skipped until AWS exists (2026-12-30)
Without `AWS_DEPLOY_ROLE_ARN` the deploy job failed at the credentials step after every green CI on main. It now skips.

## D-051 Empty flatten in the local lake, and volume guards (2026-12-30, bug found by the first local rebuild)
The first `make rebuild-data` extracted all 500 companies and flattened 0 facts. SEC's format was unchanged and the raw
files were intact: `Lake.list_keys` in local mode treated the prefix `manifests/date=D/extract_` as a directory, while
S3 treats it as a string prefix, so flatten saw no extraction records. The same made `detect`'s cleanup of old extract
manifests a no-op locally. The 5-company fixture is prebuilt Parquet and never ran extract then flatten locally; a test
now does. Flatten, freeze and load accepted an empty result; dbt's AAPL test was the first thing to fail. Now
(`checks.py`): flatten fails if a changed company has no extraction record; flatten, freeze and verify fail on zero
facts, or, from 20 companies up, if under 80% of companies have facts or the mean is under 500 rows; a load that replaces
the raw tables fails on zero facts. The limits are loose on purpose (a normal full run has thousands of rows per company).
`make reflatten` redid flatten from the saved raw files and corrected `results/backfill.json`; its extraction figures are
from the original SEC run.

## D-052 Why the 2026-12-30 results differ from the 2026-11-14 ones (2026-12-30)
Evidence: the frozen input was rebuilt on DuckDB a second time with only rows filed by 2026-11-13 (in a scratch folder).
- **Newer filings.** 2,783 of 1,158,863 facts were filed after 2026-11-13. Without them the fact count is 1,156,080,
  exactly the old backfill's.
- **Coverage 83.75 -> 83.56%.** The 12-quarter window moved from 2023Q3-2026Q2 to 2023Q4-2026Q3 (D-020). With the
  date-cut data it is 83.72% on the old window.
- **One company less (501 -> 500).** The old dbt and coverage results were made before D-043, while Kenvue's old rows
  were still in the warehouse: 72,144 expected company-quarters against 72,000 (144 = one company), and 625 more raw
  fact rows than that day's backfill had extracted.
- **dbt tests 103 -> 105 passing.** D-043 added the two `raw.universe` key tests after that results file was written.
- **Filings 18,121 -> 18,035**, although 67 are newer. Likely `filings.recent` in SEC's submissions files dropping
  older entries; **not verified**, the old files are gone. Fact values do not depend on this list (D-012).
- Unchanged: assets identity 99.41%, 19 companies without financials, 1 warn.
Not regenerated (they need Docker): publish proofs, Airflow runs, load test, e2e and tests.json, still from 2026-11-14.

## D-053 Three timing faults in the e2e tests; CI once per pull request (2026-12-30)
PR #1's e2e job failed. `web/`, `api/`, `deploy/` and the fixture are the same as on main, so the branch did not cause
it, and no expected value depends on newer data. Reproduced locally (Postgres 16, API on JDK 22, `ng serve`).
- **429 test, attempt 1.** Only the profile request was stubbed. The fixture has no NVDA, so the financials request got
  a real 404 whose snack bar replaced the 429 one. Now both requests are stubbed with the 429.
- **429 test, attempt 2.** Angular Material 22 renders a snack bar's text and Dismiss button inside `aria-hidden="true"`
  and moves them to the live region 150 ms later. axe ran inside that window (`aria-hidden-focus`). The test now waits
  for the single snack bar to reach the live region.
- **History dialog** (same kind of fault, seen once locally and hidden by the retry): axe measured `color-contrast`
  during the fade-in. The test now waits for the dialog to finish opening.
The axe check, its impact levels and every earlier assertion are unchanged. The app is unchanged: the two Material
states last a fraction of a second.
- **CI trigger.** `push` is limited to main; PR branches run through `pull_request`. A branch without a PR gets no CI.
