# SEC Financials Platform: A-to-Z Build Guide

**Project 2 of 5 to build** (P1 in the master plan): a data engineering project with a full software stack.

**How to use this file:** it lives in the repo as `SPEC.md`, next to `CLAUDE.md`. SPEC.md is the source of truth. Build one phase at a time (section 15). Every phase ends with a **Check** whose real output must be shown.

---

## 1. What you are building

**One-line pitch:** a daily pipeline turns SEC EDGAR filings for about 500 large US companies into one trustworthy financials table, and a web app lets anyone search a company, see clean quarterly and annual numbers (including what was known on any past date), compare companies, screen by metric, and see proof that the data is fresh and tested.

**The distinct engineering problem:** SEC XBRL data is messy. The same number appears in many filings, companies switch tags over time, 10-Qs mix 3-month and year-to-date figures, Q4 is never reported directly, fiscal years don't match calendar years, and restatements change history. The platform turns that into one fact table with clear rules and tests, then serves it through an API that never shows a half-loaded table.

### What it proves

| Track | Proof |
|---|---|
| DE | Rate-limited, incremental, idempotent extraction; S3 raw and Parquet layers; Snowflake (and DuckDB) warehouse; dbt staging → intermediate → marts with SCD Type 2, data-quality tests, unit tests and a coverage report; Airflow orchestration with retries, backfill and alerts; atomic publish to Postgres |
| SWE | Java 21 Spring Boot REST API (layered, dependency injection, keyset pagination, ETags, API-key rate limiting, Flyway, Problem Details errors, OpenAPI); Angular frontend with RxJS and Angular Material; JUnit 5, Testcontainers, ArchUnit, jqwik, Cypress; Docker; ECS Fargate with Terraform; GitHub Actions with OIDC (no AWS keys stored) |

**The interview story:** "The pipeline is incremental and idempotent, so rerunning a day is safe. dbt encodes every XBRL rule as a model with a test. The app reads Postgres, not the warehouse, and a publish swaps tables in one transaction, so readers see the old data or the new data, never half. I proved that by SIGKILLing the publisher mid-load."

### Resume lines this build must make true (SWE version)
- "Built a Java 21 Spring Boot REST API with a layered controller-service-repository design and dependency injection: keyset pagination, ETag caching, API-key rate limiting, and Flyway migrations."
- "Built an Angular (RxJS) frontend for company search and financial charts; JUnit 5 and Testcontainers integration tests, Cypress end-to-end tests; deployed to ECS Fargate with Terraform and GitHub Actions."
- "*Data:* a daily Airflow pipeline loads SEC filings for about 500 companies into Snowflake; dbt models with data-quality tests publish to PostgreSQL by atomic table swap, proven by a kill-mid-publish test."

**Stack line:** Java 21, Spring Boot, Angular, PostgreSQL, Airflow, dbt, Snowflake, AWS ECS Fargate, Terraform, JUnit 5, Cypress.

**Versions:** the old resume says "Spring Boot 3" and "Angular 18". Spring Boot 3.5 open-source support ended June 30, 2026, and Angular 18 is out of support. Build on the current Spring Boot 4.x and the current Angular major (22.x at the time of writing). The resume is updated to the versions actually used after the build.

**Numbers:** "about 500 companies", "12 metrics" and "8 requests per second" are design scope, not results. Every measured number (rows, tests, coverage, latency, timings) comes from `results/*.json`.

---

## 2. Scope

### In scope
- **Universe:** about 500 companies, chosen by a reproducible rule from SEC data (section 5.3).
- **12 metrics** (section 6.4), quarterly and annual, with derived values flagged.
- **History and restatements:** every reported version of a value is kept; the latest filed wins in the main table.
- **Point-in-time queries:** "what was known as of date D" (latest filed on or before D). No look-ahead.
- **Daily incremental pipeline** plus a full backfill command.
- **Three warehouse targets:** DuckDB (dev, CI, and fallback), Snowflake (production during the trial) and BigQuery (free sandbox; added 2026-12-30, DECISIONS.md D-047), running the same dbt models from one frozen Parquet input (D-045).
- **Serving:** Postgres, published atomically.
- **Web app:** search, company page, compare, screener, pipeline status, API key page.
- **Public read API** with self-serve API keys and rate limits.
- **Deployment:** AWS ECS Fargate behind an ALB with HTTPS, RDS Postgres, a scheduled pipeline task, all in Terraform; CI/CD with GitHub Actions and OIDC.

### Out of scope
User accounts and logins, Kafka, Spark, Kubernetes, real-time ingestion, IFRS filers (listed as excluded in the coverage report), full-text parsing of filings, segment data, price or market data, investment advice.

---

## 3. Architecture

```
                 SEC EDGAR (data.sec.gov, www.sec.gov)  ◄── 8 requests/s max, User-Agent from env
                                │
   Airflow DAG sec_financials_daily (LocalExecutor)
   detect_new_filings → extract_companyfacts (mapped in batches) → flatten_to_parquet
        → load_warehouse → dbt_build → coverage_report → publish → record_run
                                │
   S3: raw/date=YYYY-MM-DD/CIK##########.json.gz   (bronze, exact bytes)
       parquet/facts/date=YYYY-MM-DD/part-*.parquet (one row per fact)
       parquet/companies/…, parquet/filings/…
                                │
   Warehouse: Snowflake (prod during trial) or DuckDB (dev, CI, fallback)
       raw.* → dbt staging → intermediate → marts (+ snapshot, seeds, tests)
                                │  publish: COPY into serving.<t>__new, verify, swap in one transaction
                                ▼
   PostgreSQL  serving.* (owned by Flyway, filled by the publisher)   app.* (API keys)
                                ▲
   Spring Boot API (Java 21, virtual threads) ── Caffeine cache, Bucket4j limits, ETags
                                ▲  /api/*
   nginx (serves the Angular build, proxies /api)  ◄── Browser (Angular SPA)
```

### On AWS
- **Bootstrap stack** (kept, cheap): Terraform state bucket, data bucket (`raw/`, `parquet/`), ECR repositories (`api`, `web`, `pipeline`), the GitHub OIDC provider and the deploy role.
- **App stack** (can be destroyed and recreated to save money): a VPC with two public subnets and **no NAT gateway**, an ALB with an ACM certificate (HTTP redirects to HTTPS), an ECS cluster, one Fargate service `web` (two containers in one task: nginx and the Spring Boot API), RDS PostgreSQL (single-AZ, not publicly accessible, reachable only from the ECS security groups), Secrets Manager, CloudWatch log groups (14-day retention), and the pipeline:
  - an ECS task definition for the Airflow image
  - an **EventBridge Scheduler** schedule that runs it once a day
  - the task executes one DAG run and exits, so the pipeline costs minutes per day instead of a 24/7 Airflow cluster (MWAA would cost far more than the rest of the stack)
- Tasks get AWS access only through task IAM roles. No AWS keys anywhere.

### Key design decisions (be able to explain each)
1. **Flatten in Python, not in SQL.** The extractor archives the exact JSON to S3 (bronze) and writes Parquet with one row per fact. Both warehouses load the same Parquet, so dbt models stay portable (no `FLATTEN` vs `unnest` differences).
2. **The app reads Postgres, not the warehouse.** Fast, cheap, and it keeps working when Snowflake is suspended or the trial ends.
3. **Flyway owns the serving schema; the publisher only moves data.** The publisher creates `serving.<t>__new (LIKE serving.<t> INCLUDING ALL)`, copies rows, verifies counts and checksums, then renames tables in one transaction. A schema change always starts as a Flyway migration.
4. **Periods come from dates, never from `fy`/`fp`.** In companyfacts, `fy` and `fp` describe the filing a fact came from, not the fact's own period (the Phase 0 probe must confirm this with evidence).
5. **Every rule is data or a tested model.** Tag priorities live in a dbt seed; Q4 derivation, YTD differencing and fiscal labels are dbt models with dbt unit tests.
6. **Point-in-time by design.** `fct_financials_history` keeps every version with its `filed` date, so "as of D" is a filter, not a rebuild.
7. **ETags from the data version.** Data changes only when a publish happens, so the ETag is `"<publish_id>-<hash of path and query>"`. The API answers `If-None-Match` with 304 **before** running any query (Spring's `ShallowEtagHeaderFilter` would still run the query and hash the body).
8. **Cache keys include the data version.** After a publish, new requests miss the cache automatically; old entries age out. No manual invalidation.
9. **Rate limits in memory (Bucket4j + Caffeine)** because production runs one API task. With more tasks this needs a shared store (Redis); that limit is written in the README.
10. **No NAT gateway:** tasks sit in public subnets with public IPs, but their security groups accept traffic only from the ALB. This saves the largest fixed cost of a small VPC.

---

## 4. Repo layout

**Repo name:** `sec-financials-platform` (public).

```
sec-financials-platform/
  CLAUDE.md  SPEC.md  README.md  VERSIONS.md  PROBE.md  PROGRESS.md  DECISIONS.md  BLOCKERS.md
  Makefile  .env.example  .gitignore  .github/workflows/{ci.yml,deploy.yml}
  pipeline/                     # Python package: SEC client, universe, extract, flatten, load, publish, coverage, crosscheck
    pyproject.toml  uv.lock  src/secfin_pipeline/…  tests/  fixtures/sec/  # recorded SEC responses for tests
  dbt/                          # dbt project: models/{staging,intermediate,marts}, seeds, snapshots, tests, macros
    profiles.yml (env-driven, targets: duckdb, snowflake, ci)
  airflow/
    Dockerfile  dags/sec_financials_daily.py  run_once.sh   # run_once.sh = the production entrypoint (one DAG run, then exit)
  api/                          # Spring Boot (Maven wrapper)
    pom.xml  src/main/java/io/github/aditya388182/secfin/{web,service,repository,domain,config,ratelimit}
    src/main/resources/{application.yml, db/migration/V*.sql}
    src/test/java/…  src/gatling/…
  web/                          # Angular workspace
    src/app/{core,api,features/{search,company,compare,screener,status,api-keys},shared}
    cypress/  nginx/default.conf
  data/fixtures/                # committed 5-company Parquet fixture for CI (SEC data is a US-government work; see data/SOURCE.md)
  deploy/compose.dev.yml  deploy/compose.e2e.yml
  infra/bootstrap/  infra/app/  infra/modules/{network,alb,ecs_web,rds,pipeline_schedule}
  scripts/                      # results, bullets, readme table, screenshots, smoke test
  results/                      # *.json written by code only
  docs/screenshots/  docs/architecture.md
```

---

## 5. Data source: SEC EDGAR

### 5.1 Endpoints (confirm each in the Phase 0 probe)
| Purpose | URL |
|---|---|
| Ticker → CIK and exchange | `https://www.sec.gov/files/company_tickers_exchange.json` |
| Company profile and recent filings | `https://data.sec.gov/submissions/CIK##########.json` (10-digit, zero-padded) |
| All XBRL facts for a company | `https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json` |
| One concept across all companies for a period | `https://data.sec.gov/api/xbrl/frames/us-gaap/{tag}/{unit}/{period}.json` (e.g. `CY2024`, `CY2024Q1`, `CY2024Q4I`) |
| Filing index (for links) | `https://www.sec.gov/Archives/edgar/data/{cik}/{accession without dashes}/` |

### 5.2 Rules (from SEC's fair-access policy)
- Every request sends `User-Agent: <name> <email>` read from `SEC_USER_AGENT`. Without it SEC returns 403. Never commit it, never log it.
- At most 10 requests per second across the whole process. **This project caps at 8** with a limiter shared by all threads (a sliding window over actual send times, at most 8 per 1.05 s: DECISIONS.md D-011).
- Retry 429 and 5xx with exponential backoff and jitter, honoring `Retry-After` when present. Give up after 5 attempts and fail the task loudly.
- Send `Accept-Encoding: gzip`. Skip a company when the sha256 of the new companyfacts bytes equals the last stored one.

### 5.3 Universe (about 500 companies, reproducible from SEC data alone)
1. Load `company_tickers_exchange.json`; keep CIKs with a ticker on NYSE or Nasdaq.
2. For the latest complete calendar year with frames data, fetch the annual frames for each revenue tag in the metric map (section 6.4) and take each CIK's largest value.
3. Rank by that revenue; take the top 500. Ties broken by CIK.
4. `make universe` writes `pipeline/universe/universe.csv` (cik, ticker, name, exchange, revenue_tag, revenue_value, frame) and `results/universe.json` (count, frame used, command, date). The file is committed and regenerated only on purpose, so daily runs use a stable list.

Banks and insurers often report revenue under other tags; whatever the rule yields is reported as found in the coverage report. Do not hand-pick companies.

### 5.4 Phase 0 probe (write PROBE.md with evidence: the URL, the JSON excerpt, the answer)
Fetch submissions and companyfacts for AAPL (52/53-week year ending in September), MSFT (year ends in June), WMT (year ends in January), META (renamed from Facebook), and one company with a recent 10-K/A (find one from submissions). Answer:
1. The real field names under `facts → us-gaap → <tag> → units → <unit>` (expected: start, end, val, accn, fy, fp, form, filed, frame).
2. Do `fy`/`fp` describe the fact's period or the filing's? (Expected: the filing's.) If confirmed, periods come only from start/end.
3. Do 10-Q facts include both 3-month and year-to-date durations? Are cash-flow facts in 10-Qs year-to-date only? (Expected: yes to both.)
4. Is Q4 ever reported directly? (Expected: no. **Probe result: yes in 10-Ks filed up to about 2020 (old quarterly-data note); not in recent ones. See DECISIONS.md D-003.**)
5. What does `frame` contain, and how often? Does it label AAPL's 52/53-week quarters?
6. Which revenue tags appear across the five companies? Draft the priority order.
7. Does submissions include `formerNames` with from/to dates (META)? Does it include `fiscalYearEnd`?
8. Time a full fetch of the five companies at 8 requests/s; extrapolate to 500. Record response sizes.
If an answer contradicts this spec, record the evidence and the change in DECISIONS.md, update SPEC.md, and continue.

---

## 6. Pipeline (Python package `secfin_pipeline`, Python 3.12, uv)

### 6.1 SEC client (`sec_client.py`)
- `httpx` client with HTTP/2 off, gzip, timeouts (connect 10 s, read 60 s), the shared 8 req/s token bucket, retries per 5.2.
- Logs one JSON line per request (url path, status, bytes, ms, attempt), never the User-Agent.
- Counts requests, retries and 429s for `results/backfill.json`.

### 6.2 Extract (incremental and idempotent)
- **State table** `pipeline.filing_state` in Postgres (Flyway-owned): cik, last_accession, last_filed, companyfacts_sha256, updated_at.
- `detect_new_filings(logical_date)`: fetch submissions for the universe; a CIK is "changed" if its newest 10-K, 10-Q, 10-K/A or 10-Q/A accession differs from the state. Backfill mode marks every CIK changed.
- `extract_companyfacts(ciks, logical_date)`: fetch companyfacts; write the exact bytes gzipped to `s3://<bucket>/raw/date=<logical_date>/CIK##########.json.gz`; skip unchanged hashes.
- Rerunning the same logical date overwrites the same keys and produces the same output. State updates happen only after the whole run publishes successfully (in `record_run`), so a failed run is retried from scratch.

### 6.3 Flatten to Parquet (`flatten.py`)
- Keep only tags present in the metric map seed (plus `dei` shares outstanding if used). Keep every unit row.
- **facts** schema: `cik INT, taxonomy STR, tag STR, unit STR, start DATE NULL, end DATE, val DECIMAL(38,6), accn STR, fy INT NULL, fp STR NULL, form STR, filed DATE, frame STR NULL, source_sha256 STR, run_date DATE`.
- **companies**: cik, name, tickers[], exchanges[], sic, sic_description, fiscal_year_end (MMDD), state_of_incorporation, run_date.
- **former_names**: cik, name, from_date, to_date.
- **filings**: cik, accn, form, filing_date, report_date, primary_document.
- Written with pyarrow to `s3://<bucket>/parquet/<table>/date=<run_date>/part-0.parquet`. Exact decimals, never floats, for `val`.

### 6.4 The 12 metrics (dbt seed `metric_tag_map.csv`: metric, tag, priority, unit, period_type, additive)
Draft priorities; the probe adjusts them and DECISIONS.md records why.

| Metric | Tags in priority order | Unit | Type | Additive |
|---|---|---|---|---|
| revenue | Revenues, RevenueFromContractWithCustomerExcludingAssessedTax, RevenueFromContractWithCustomerIncludingAssessedTax, SalesRevenueNet (order changed by the probe: DECISIONS.md D-004) | USD | duration | yes |
| cost_of_revenue | CostOfRevenue, CostOfGoodsAndServicesSold, CostOfGoodsSold | USD | duration | yes |
| gross_profit | GrossProfit (else derived: revenue − cost_of_revenue, flagged) | USD | duration | yes |
| operating_income | OperatingIncomeLoss | USD | duration | yes |
| net_income | NetIncomeLoss, ProfitLoss | USD | duration | yes |
| eps_diluted | EarningsPerShareDiluted, EarningsPerShareBasicAndDiluted | USD/shares | duration | **no** |
| total_assets | Assets | USD | instant | n/a |
| total_liabilities | Liabilities (else derived: liabilities_and_equity − equity including NCI, flagged) | USD | instant | n/a |
| stockholders_equity | StockholdersEquity, StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest | USD | instant | n/a |
| liabilities_and_equity | LiabilitiesAndStockholdersEquity | USD | instant | n/a |
| cash | CashAndCashEquivalentsAtCarryingValue, CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents | USD | instant | n/a |
| operating_cash_flow | NetCashProvidedByUsedInOperatingActivities, NetCashProvidedByUsedInOperatingActivitiesContinuingOperations | USD | duration | yes |

Tag choice is per company, metric and period: the highest-priority tag present wins, and the tag used is stored. A company that switched tags (for example to the ASC 606 revenue tag in 2018) shows the switch in the coverage report.

### 6.5 Load the warehouse (`load.py`, chosen by `WAREHOUSE=duckdb|snowflake|bigquery`)
- **DuckDB:** `warehouse/dev.duckdb`; read the run's Parquet (httpfs against moto or S3, or a local download) into `raw.facts`, `raw.companies`, `raw.former_names`, `raw.filings`. In production on Fargate, the DuckDB file is rebuilt each run from all Parquet in S3 (the data is small).
- **Snowflake:** key-pair auth (service user), `PUT` the Parquet files to an internal stage, `COPY INTO raw.<table> … MATCH_BY_COLUMN_NAME = CASE_INSENSITIVE`, then `ALTER WAREHOUSE … SUSPEND` at the end of the run. The warehouse is XS with auto-suspend 60 s and a resource monitor.
- **BigQuery:** application-default credentials, Parquet load jobs that replace the raw tables (the sandbox has no DML; D-047).
- Loads are idempotent per run_date (delete that run_date's rows, then insert, in one transaction).

### 6.6 dbt project (dbt Core with dbt-duckdb and dbt-snowflake; one project, two targets)
**Rule:** no adapter-specific SQL in models. Use dbt's cross-database macros; where unavoidable, an `adapter.dispatch` macro with both implementations and a test.

- **Sources:** `raw.facts`, `raw.companies`, `raw.former_names`, `raw.filings`, with freshness on `run_date` (warn after 2 days, error after 4).
- **Seeds:** `metric_tag_map`, `excluded_companies` (IFRS filers or other documented exclusions; may be empty).
- **Staging:** `stg_facts` (typed; because each companyfacts download is a full snapshot of that company's history, keep only rows from each CIK's latest `run_date`, then drop exact duplicates on every column except `run_date` and `source_sha256`), `stg_companies` (latest row per CIK), `stg_former_names`, `stg_filings`.
- **Intermediate:**
  - `int_facts_mapped`: joins the seed, picks the highest-priority tag per company × metric × period, keeps `tag_used`; only facts from periodic financial-statement forms (10-K, 10-Q, amendments, transition reports: DECISIONS.md D-015).
  - `int_durations`: classifies duration facts by length: quarter (80–100 days), half (170–190), nine months (260–285), year (350–380); others dropped and counted.
  - `int_quarters`: a direct quarter fact if present (this includes a directly reported Q4, which older 10-Ks contain: DECISIONS.md D-003); otherwise derived from consecutive year-to-date facts that share a start date (Q2 = H1 − Q1, Q3 = 9M − H1); Q4 = FY − (Q1 + Q2 + Q3) for additive metrics only, when no direct Q4 exists. Derived rows have `derived = true`. If any input is missing, the value stays null.
  - `int_fiscal_calendar`: labels each period end with fiscal year and quarter, anchored on the company's actual fiscal-year ends (from its 12-month facts) and, outside those, on `fiscal_year_end` ± 7 days for 52/53-week years; a fiscal year is identified by its end date (DECISIONS.md D-018).
  - `int_instants`: balance-sheet values at each period end.
- **Marts:**
  - `dim_company` (SCD Type 2: valid_from, valid_to, is_current): built from the `snap_companies` snapshot going forward, plus history seeded from `formerNames` (confirmed by the probe; overlapping windows and repeats of the current name are normalized as in DECISIONS.md D-005).
  - `dim_metric`: the 12 metrics with label, unit, type, additive, description.
  - `fct_financials_history`: every version of every value (company × metric × period_type × period_end × accn), with `filed`, `form`, `tag_used`, `derived`, `derivation`; period_end is canonical per fiscal period and each version keeps its `reported_period_end` (DECISIONS.md D-019).
  - `fct_financials`: grain company × metric × period_type (quarter, annual) × period_end; the latest `filed` wins; `restated = true` when an earlier version had a different value; keeps `first_reported_value`.
  - `mart_company_quarterly`: gross, operating and net margins; YoY and QoQ growth; rank within the same 2-digit SIC by revenue (window functions).
  - `mart_coverage`: per company and metric: quarters present out of the last 12, tags used, derived counts.
- **Snapshot:** `snap_companies` (check strategy on name, tickers, sic).
- **Tests:**
  - generic: `unique`, `not_null`, `relationships`, `accepted_values` on every mart key and enum
  - singular:
    - `Assets = LiabilitiesAndStockholdersEquity` within 0.5% where both exist (severity warn; the pass rate goes to results). Do not test Liabilities + StockholdersEquity, because noncontrolling interests break that identity.
    - no `period_end` after `filed`
    - for additive metrics, Q1 + Q2 + Q3 + derived Q4 equals FY exactly (derived Q4 only; a direct Q4 is SEC's figure and is not adjusted)
    - **amendment test:** for the 10-K/A company from the probe, `fct_financials` holds the amended value and `fct_financials_history` holds both
    - **SCD2 test:** for META, exactly one current row, validity windows don't overlap, and the former name has the right dates
    - **52/53-week test:** AAPL's quarters get the expected fiscal labels
  - **dbt unit tests** (tiny inline fixtures): tag priority, YTD differencing, Q4 derivation (including a missing quarter → null), 52/53-week labeling, restatement flag.

### 6.7 Coverage and cross-check
- `coverage_report.py` → `results/coverage.json`: per metric, the % of company-quarters covered in the last 12 quarters; the whole-universe %; companies with tag switches; derived counts; excluded companies with reasons. The Pipeline Status page shows it.
- `crosscheck.py` → `results/crosscheck.json`: for a seeded random sample of 100 (company, metric, calendar period) rows whose source fact carries a `frame` label, fetch SEC's frames API value and compare with `fct_financials`. Report matches, mismatches with a reason each, and the sample seed. This checks the selection logic (dedup, latest filed, period choice) against SEC's own per-period view. It is not a check of SEC's data.

---

## 7. Serving and the atomic publish

### 7.1 Serving tables (Flyway migrations in `api/src/main/resources/db/migration`)
- `serving.companies` (cik PK, ticker, name, exchange, sic, sic_description, fiscal_year_end); indexes: `lower(ticker)`, `lower(name) text_pattern_ops`, `(name, cik)` for keyset.
- `serving.financials` (fct_financials), `serving.financials_history`, `serving.company_quarterly`, `serving.coverage`; indexes that match every API query (section 9).
- `serving.publish_log` (publish_id bigserial, run_id, published_at, row counts per table JSON, checksums JSON, dbt summary JSON, warehouse target, git commit).
- `pipeline.filing_state`, `pipeline.runs` (one row per DAG run: status, timings per task, requests, rows, error).
- `app.api_keys` (id, key_prefix, key_sha256, label, created_at, created_ip_hash, last_used_at, revoked).

### 7.2 Publish algorithm (`publish.py`)
1. For each serving table T: `DROP TABLE IF EXISTS serving.T__new; CREATE TABLE serving.T__new (LIKE serving.T INCLUDING ALL);` then `COPY` the mart rows in (binary or CSV streaming, not row-by-row inserts).
2. Verify: row count equals the warehouse count, and a checksum (sum of a stable hash per row, or count plus sums of numeric columns) matches. Any mismatch aborts before the swap.
3. One transaction: lock every serving table up front with `SET LOCAL lock_timeout = '200ms'` (below Postgres's deadlock_timeout, so a reader is never the deadlock victim); for every T: rename T → T__old, T__new → T; drop every T__old; restore the index names; insert the `publish_log` row. Commit. If the locks are not granted, roll back and retry with jitter (up to 50 attempts). Multi-table readers name serving tables in a canonical order. (Changed from 5 s / 3 retries after the concurrent-read proof: DECISIONS.md D-022.)
4. Leftover `__new` tables from a killed run are dropped at the start of the next run. Index names must not accumulate across publishes (rename them, or verify Postgres's generated names stay bounded).

### 7.3 Proof tests (pytest against real Postgres)
- **Kill mid-publish:** start the publisher in a subprocess with a test-only hook (`PUBLISH_PAUSE_BEFORE_SWAP=seconds`); SIGKILL it after the copy and before the swap. Assert: the serving tables still return the previous version's exact rows and checksums, `publish_log` is unchanged, the API returns 200 with the old `X-Data-Version`. Then rerun: it cleans the leftovers and publishes the new version.
- **Kill during the swap transaction:** SIGKILL inside the transaction (hook `PUBLISH_PAUSE_IN_SWAP`); assert a rollback to the old version.
- **Concurrent reads:** 20 reader threads query the serving tables in a loop for the whole publish; every query succeeds, and each sees either the old or the new version, never a mix or an empty table.
- Results go to `results/publish_test.json` (reads attempted, errors, versions seen, timings).

---

## 8. Airflow

### 8.1 DAG `sec_financials_daily`
- Airflow 3.x, TaskFlow API, LocalExecutor, metadata in Postgres (database `airflow`).
- Schedule: daily at 06:00 UTC; `catchup=False`; `max_active_runs=1`.
- Tasks: `detect_new_filings` → `extract_companyfacts` (dynamic task mapping over batches of 50 CIKs) → `flatten_to_parquet` → `load_warehouse` → `dbt_build` → `coverage_report` → `publish` → `record_run`.
- No changes found → short-circuit to `record_run`, which records "no new filings".
- Retries: 3, exponential backoff starting at 1 minute. `on_failure_callback` posts to `ALERT_WEBHOOK_URL` when set (Discord or Slack webhook), and always writes the error to `pipeline.runs`.
- **dbt runs in its own virtualenv inside the Airflow image** (`/opt/dbt-venv/bin/dbt`), because dbt and Airflow pin conflicting dependencies. `dbt_build` parses `target/run_results.json` into the run record.
- Params: `backfill: bool` (all CIKs changed), `warehouse: duckdb|snowflake`.

### 8.2 Production mode: one DAG run per day, then exit
`airflow/run_once.sh` is the container entrypoint on Fargate: migrate the metadata DB, run exactly one DAG run for the logical date, exit 0 on success and non-zero on failure.
- **Preferred:** `airflow dags test sec_financials_daily <date>`.
- **Fallback** if Airflow 3 requires its API server for task execution in that mode: start `airflow standalone` in the background, trigger the DAG with the CLI, poll its state, then exit with the result.
- Prove the chosen command locally: run the production image with `run_once.sh` against the compose Postgres and moto; the run must appear in `pipeline.runs` and in the Airflow UI history. Record the choice in DECISIONS.md.

### 8.3 Local
`make airflow-up` starts api-server, scheduler and dag-processor (LocalExecutor) in compose; the UI is on 127.0.0.1:8088. `make backfill` triggers a backfill run. `make run-daily DATE=YYYY-MM-DD` triggers one day.

---

## 9. API contract (Spring Boot 4.x, Java 21, Maven)

**Base path** `/api/v1`. JSON only. Errors are RFC 9457 Problem Details (`application/problem+json`: type, title, status, detail, instance, plus `code`). Never return stack traces.

| Method and path | Purpose | Notes |
|---|---|---|
| `GET /companies?q=&limit=&cursor=` | prefix search on ticker and name | keyset on (name, cik); limit 1–50, default 20; returns `next_cursor` |
| `GET /companies/{ticker}` | profile, current name, former names, SIC, fiscal year end, data coverage | 404 Problem if unknown |
| `GET /companies/{ticker}/financials?metrics=&freq=quarterly\|annual&from=&to=&as_of=` | time series for 1–12 metrics | each point: value, period_end, fiscal label, derived, restated, tag_used, accn, filing_url; `as_of` returns the latest version filed on or before that date |
| `GET /companies/{ticker}/financials/history?metric=&period_end=` | every reported version of one value | for the restatement view |
| `GET /compare?tickers=&metric=&freq=` | 2–4 companies, one metric | 400 for more than 4 |
| `GET /screener?metric=&min=&max=&sic2=&limit=&cursor=` | latest annual value filter | keyset on (value desc, cik) |
| `GET /metrics` | the 12 metric definitions | |
| `GET /pipeline/status` | last runs, durations, rows, dbt pass/warn/fail, freshness, current data version | |
| `GET /coverage` | coverage summary and per metric | |
| `POST /keys` `{label}` | create an API key; returns the key once | stores only SHA-256; max 3 keys per IP per day (429 after) |
| `GET /actuator/health/liveness`, `/actuator/health/readiness` | probes | readiness includes the database |
| `/api/v1/openapi.json`, `/api/docs` | springdoc OpenAPI and Swagger UI | |

### Cross-cutting behavior
- **Layers:** `web` (controllers and request/response records) → `service` (rules: cursor encoding, metric validation, as-of logic, caching) → `repository` (Spring Data JDBC for `app.api_keys`; `JdbcClient` with explicit SQL for read queries). Constructor injection only. An **ArchUnit** test enforces that controllers never touch repositories.
- **Keyset cursors:** base64url of the last row's sort keys plus a version byte; a tampered cursor → 400 Problem.
- **ETag:** `"<publish_id>-<sha256(path + sorted query)[0:16]>"`; `If-None-Match` match → 304 with no query run; `Cache-Control: public, max-age=60`; every response has `X-Data-Version`.
- **Cache:** Spring Cache with Caffeine (max 10,000 entries, expire after write 1 hour), keys include the current `publish_id`. The current `publish_id` is refreshed from `publish_log` every 30 s.
- **Rate limits (Bucket4j, buckets held in Caffeine):** anonymous 60 requests/minute per client IP; with `X-API-Key` 600/minute per key. Headers `X-RateLimit-Limit`, `X-RateLimit-Remaining`; 429 Problem with `Retry-After`. Client IP comes from `X-Forwarded-For` **only** when the request came from a trusted proxy (nginx and the ALB), never blindly.
- **Validation:** Jakarta Bean Validation on parameters; 400 Problem lists every bad field.
- **Virtual threads on** (`spring.threads.virtual.enabled=true`).
- **Logs:** Spring Boot structured JSON logging; a request id in every log line and in an `X-Request-Id` response header.
- **Metrics:** Micrometer `/actuator/prometheus`, not routed through nginx.
- **Flyway** runs at startup (one API task in production; with several tasks, migrations would move to a one-off task; write that in the README).

---

## 10. Frontend (Angular, current major)

### Libraries
Angular (standalone components, signals, built-in control flow), Angular Material (Material 3 theme), RxJS, Chart.js through a small wrapper component written in this repo (no third-party Angular chart wrapper, so upgrades don't wait on it), `openapi-typescript` for API types.

### API layer
- Types are generated from the API's `openapi.json` into `src/app/api/schema.d.ts`. `make contract` regenerates them; CI fails on any diff. No hand-written request or response types.
- An `HttpClient` interceptor adds `X-API-Key` when the user saved one (localStorage, wrapped in try/catch) and turns Problem Details into user-visible messages (snackbar), including the 429 retry time.

### Pages
1. **Search (home):** typeahead with `debounceTime(250)`, `distinctUntilChanged`, `switchMap` (stale requests cancelled); keyboard navigation; recent companies.
2. **Company:** KPI tiles (latest revenue, net income, margins, YoY); charts (revenue and net income bars, margin lines, growth); quarterly/annual toggle; a table with CSV export; per-value footnotes (tag used, derived, restated badge with a "history" dialog, SEC filing link); an **as-of date picker** that reloads values known on that date.
3. **Compare:** 2–4 tickers, one metric, one chart and table.
4. **Screener:** metric, min/max, optional SIC; results with "load more" (keyset).
5. **Pipeline Status:** last 14 runs (status, duration, rows, requests), dbt tests pass/warn/fail, coverage per metric, freshness, current data version.
6. **API:** create a key (shown once, copy button), curl examples, a link to Swagger UI, the rate limits.

### Quality
- Strict TypeScript; no `any`; ESLint (angular-eslint) clean.
- Every input has a label; focus states; color is never the only signal; `cypress-axe` finds 0 serious or critical issues on every page.
- Loading, empty and error states on every page.

---

## 11. Testing (every suite's counts go to `results/tests.json`)

| Suite | Tooling | Must cover |
|---|---|---|
| pipeline | pytest, respx (recorded SEC fixtures), moto, Testcontainers or compose Postgres | rate limiter never exceeds 8/s (timed test), Retry-After honored, 403 without User-Agent surfaced clearly, gzip and hash skip, flatten schema and decimals, incremental detection, idempotent rerun (same output twice), publish proofs (7.3) |
| live contract | pytest marker `live`, not in default `make test` | fetch one company, validate the JSON shape against a JSON Schema, so SEC format drift fails loudly (nightly in CI) |
| dbt | `dbt build` on DuckDB with the committed fixture | all generic, singular and unit tests; snapshot runs twice without duplicates |
| api unit and slice | JUnit 5, Mockito, `@WebMvcTest` | validation errors, Problem Details shape, cursor round trip and tamper, ETag 304 without a repository call, rate-limit headers and 429, trusted-proxy IP logic |
| api integration | JUnit 5, Testcontainers (PostgreSQL), Flyway | every endpoint against a database filled by the real publisher from the fixture; as-of queries; keyset paging |
| api properties and architecture | jqwik, ArchUnit | keyset paging over random data and page sizes has no gaps or duplicates; layering rules |
| web unit | the Angular CLI's default runner, `HttpTestingController` | typeahead cancels stale requests, interceptor error messages, chart wrapper, CSV export, as-of reload |
| e2e | Cypress + cypress-axe against the compose stack | search → company → chart; as-of changes a value; compare; screener paging; status page; a 429 shown to the user (stubbed); accessibility on every page |
| load | Gatling (Java DSL) | a local run against the compose stack: requests, errors, p50/p95/p99 → `results/api_latency.json`, labelled local |

Coverage: JaCoCo report for the API; the measured line coverage goes to `results/tests.json`. No coverage target is promised.

---

## 12. Containers, CI/CD and Terraform

### 12.1 Docker
- `api`: multi-stage (Maven build with a cached `.m2` → JRE 21 runtime), non-root, pinned by digest, healthcheck on readiness.
- `web`: multi-stage (Node build → nginx), non-root, SPA fallback, `/api` proxy to the API, long cache for hashed assets, security headers (CSP, X-Content-Type-Options, Referrer-Policy; HSTS in production).
- `pipeline`: FROM the official Apache Airflow 3.x image for Python 3.12, installs `secfin_pipeline` with Airflow's constraints file, and dbt in `/opt/dbt-venv`.
- `deploy/compose.dev.yml`: postgres (databases `secfin` and `airflow`), moto, airflow (init, api-server, scheduler, dag-processor), api, web. Every port bound to 127.0.0.1. `make dev` brings it up with the fixture published, so a visitor sees data with zero setup.

### 12.2 CI (`.github/workflows/ci.yml`, every PR and every push to main; D-053)
Jobs: pipeline (ruff, pytest, dbt build on the fixture) · api (`./mvnw verify` with Testcontainers, JaCoCo) · web (lint, unit tests, production build, `make contract` with no diff) · e2e (compose with the fixture, Cypress, screenshots and videos as artifacts on failure) · infra (`terraform fmt -check`, `terraform validate` for both stacks, tflint with the AWS ruleset, `trivy config`) · images (build all three for linux/amd64). A nightly schedule runs the live contract test.

### 12.3 Deploy (`.github/workflows/deploy.yml`, on push to main after CI passes, GitHub environment `production`)
1. Assume the deploy role with **GitHub OIDC** (`aws-actions/configure-aws-credentials`); the role's trust policy allows only `repo:<owner>/sec-financials-platform:environment:production`.
2. Build and push `api`, `web` and `pipeline` images to ECR, tagged with the commit SHA.
3. Register new task definition revisions (web task: nginx + api; pipeline task), update the ECS service, wait for stability.
4. Smoke test against `https://sec.<domain>`: readiness, a company search, a financials call, an ETag 304, a 429 after a burst. Upload `results/deploy_smoke.json` as an artifact.
5. `workflow_dispatch` also offers "run the pipeline once now" (ECS RunTask of the pipeline task).

### 12.4 Terraform (pinned Terraform and AWS provider versions, local modules)
- **`infra/bootstrap/`** (apply once from your laptop with your own AWS login; state starts local and is then migrated into the bucket it creates with `terraform init -migrate-state`):
  - state bucket (versioned, encrypted, public access blocked; S3 native locking with `use_lockfile = true`)
  - data bucket (versioned, encrypted, public access blocked; lifecycle: `raw/` to Glacier Instant Retrieval after 90 days)
  - ECR repositories with scan on push and a keep-last-20 lifecycle policy
  - the GitHub OIDC provider; the **deploy role** (ECR push to these repos; ECS register task definition, update and describe the service, run task; `iam:PassRole` only for the task roles)
  - an AWS Budgets monthly budget with an email alert
- **`infra/app/`** (state in the bootstrap bucket):
  - `network`: VPC, 2 public subnets in 2 AZs, internet gateway, no NAT
  - `alb`: ALB, ACM certificate for `sec.<domain>` (DNS validation; the CNAME is an output for you to add), HTTPS listener, HTTP → HTTPS redirect, target group health check on readiness
  - `ecs_web`: cluster, task definition (nginx + api, 0.5 vCPU / 1 GB), service (desired 1), security group accepting only the ALB
  - `rds`: PostgreSQL (current major supported by RDS, db.t4g.micro, 20 GB gp3, single-AZ, `publicly_accessible = false`, master password managed by RDS in Secrets Manager, 1-day backups, `deletion_protection = false` so the stack can be paused)
  - `pipeline_schedule`: pipeline task definition (1 vCPU / 2 GB), EventBridge Scheduler daily 06:00 UTC, task role with S3 read/write on the data bucket prefixes and read on its secrets only
  - Secrets Manager entries for `SEC_USER_AGENT` and the Snowflake private key (values set by you, never in Terraform files or state outputs)
  - CloudWatch log groups, 14-day retention
- `make infra-up` / `make infra-down` apply or destroy **only** the app stack (the bootstrap stack and the data bucket stay).

---

## 13. Results, evidence and resume bullets

`results/*.json`, each with `commit`, `dirty`, `generated_at_utc` and `command`:
- `universe.json`: count, frame used, revenue tags used
- `backfill.json`: companies, filings seen, fact rows, raw bytes, Parquet bytes, wall time, requests, retries, 429s, the highest observed requests per second
- `dbt.json`: target, models, tests by status (pass, warn, fail, error), unit tests, snapshot rows, duration (from `run_results.json`)
- `coverage.json`, `crosscheck.json`, `publish_test.json`
- `tests.json`: counts per suite (section 11) and JaCoCo line coverage
- `api_latency.json`: Gatling local results, labelled local
- `airflow_run.json`: one full local DAG run: task durations, status, rows (from `pipeline.runs`)
- Phase 7 only: `adapter_diff.json` (BigQuery and Snowflake vs DuckDB on the same frozen Parquet: row counts, sums and a row digest per mart; must match exactly, any difference explained), `dbt_bigquery.json`, `bigquery_cost.json` (bytes per query with and without partitioning and clustering), `snowflake_cost.json` (query time and bytes, credits from `ACCOUNT_USAGE`), `deploy_smoke.json`

`make bullets` prints the three resume bullets with numbers from these files (for example company count, fact rows, dbt test count, coverage %, kill-test result, test counts). Missing keys print MISSING.

**README evidence pack:** what it does and the distinct problem; live link; a GIF (search → company → as-of change); the architecture diagram (Mermaid); the numbers table generated from `results/` (`make readme`); how to run (`make dev`); testing approach and CI badge; design decisions (section 3); limits (single API task for rate limits, frames cross-check scope, IFRS excluded, SEC data quirks).

---

## 14. Accounts, setup and costs (you do these; Claude Code tells you exactly what to click)

| Item | Notes |
|---|---|
| GitHub repo `sec-financials-platform` (public) | environment `production`; repository variables `AWS_REGION`, `AWS_DEPLOY_ROLE_ARN`, `APP_HOST`, `DATA_BUCKET` |
| SEC User-Agent | `"Your Name your-email"` in `.env` on the build box and in Secrets Manager for production |
| Snowflake trial | 30 days of free credits (confirm the amount at signup). Start it when you are ready to run Phase 7a; the guide has the SQL. XS warehouse, auto-suspend 60 s, a resource monitor that suspends at its quota |
| AWS | Budget alarm first. Bootstrap and app stacks from section 12.4 |
| Domain | `sec.<domain>`: an ACM validation CNAME and a CNAME (or alias) to the ALB |

**Rough monthly cost while the app stack is up** (estimates; check the AWS pricing calculator for your region): ALB about $16–25, RDS db.t4g.micro about $12–16 with storage, the 24/7 web task about $15–20, public IPv4 addresses about $3.65 each, Secrets Manager $0.40 per secret, the daily pipeline task cents, S3 and ECR cents. **About $50–70 a month in total.** `make infra-down` pauses it; the bootstrap stack and data bucket cost cents. Plan to keep it up during application season, or deploy, record `deploy_smoke.json` and screenshots, then pause.

---

## 15. Build phases (commit at the end of each, with a message naming the phase)

### Phase 0: versions, scaffolding and the SEC probe
- Pin exact versions in `VERSIONS.md`, each released at least 14 days before the build and with its source: Java 21 (Temurin latest 21.0.x), Maven wrapper, Spring Boot latest 4.x patch, springdoc compatible with it, Bucket4j, Caffeine, Testcontainers, jqwik, ArchUnit, Gatling; Node (the LTS that the Angular major supports), Angular latest stable major, Angular Material, Cypress, cypress-axe, openapi-typescript, Chart.js; Python 3.12.x, uv, Airflow latest 3.x and its constraints file, dbt-core plus dbt-duckdb and dbt-snowflake that support it, DuckDB, httpx, pyarrow, respx, moto; PostgreSQL (the newest major both RDS and the official image support), Terraform and the AWS provider, tflint, trivy.
- Scaffold the layout in section 4, `.gitignore`, `.env.example`, a Makefile with `help`.
- Run the probe (5.4) and write `PROBE.md`.
- **Check:** the repo tree, `VERSIONS.md`, `PROBE.md` with an answer and evidence for all 8 questions.

### Phase 1: SEC client, universe, extract and flatten
- `sec_client`, `universe`, `extract`, `flatten`; Flyway is not ready yet, so state uses a temporary SQL migration file that Phase 4 moves into Flyway (or create the Flyway module now; record the choice).
- `make universe`, then a **full backfill** of the universe to moto S3 and local Parquet.
- Build the committed 5-company fixture from real responses.
- **Check:** pytest output; `results/universe.json` and `results/backfill.json`; the highest observed rate ≤ 8/s.

### Phase 2: dbt on DuckDB
- Load into DuckDB, all models, seeds, snapshot, tests, unit tests; `coverage_report`; `crosscheck`.
- **Check:** `dbt build` output (models, tests by status); the amendment, SCD2 and 52/53-week tests; `results/dbt.json`, `results/coverage.json`, `results/crosscheck.json`.

### Phase 3: serving, publish and Airflow
- Serving migrations, `publish.py` with the swap, the three proof tests (7.3); the Airflow image, the DAG, `run_once.sh` proven locally (8.2), backfill and daily runs in compose, the failure callback.
- **Check:** the kill-mid-publish, kill-in-swap and concurrent-read test output; `results/publish_test.json`; one successful DAG run in the Airflow UI (screenshot) and `results/airflow_run.json`; a run with an injected failure showing retries and the failure record.

### Phase 4: Spring Boot API
- Every endpoint in section 9, every cross-cutting behavior, OpenAPI, all API test suites.
- **Check:** `./mvnw verify` output with test counts; a curl walkthrough: search, financials with `as_of`, an ETag 304, a 429 with `Retry-After`, a 400 Problem for a bad cursor.

### Phase 5: Angular frontend
- All six pages, generated types, the interceptor, unit tests, Cypress e2e with cypress-axe.
- **Check:** screenshots of every page with real data (`docs/screenshots/`), unit and Cypress output, lint and type checks clean.

### Phase 6: containers, CI, load test and Terraform
- Dockerfiles, compose, `make dev`/`make test`/`make lint`/`make e2e`, `ci.yml`, `deploy.yml`; Gatling; both Terraform stacks and modules.
- **Check:** `make lint` and `make test` clean; `make e2e` output; `results/api_latency.json`; `terraform validate`, tflint and trivy output for both stacks; images build. (A green CI run needs a push: that is a blocker for you.)

### Phase 7: live (you do the account steps; see BLOCKERS.md)
- **7a Snowflake:** run `setup.sql` in Snowsight, set the `.env` values, run the DAG with `warehouse=snowflake`, the adapter diff, the cost record. Check: `adapter_diff.json`, `snowflake_cost.json`.
- **7b AWS:** apply bootstrap, add GitHub variables and the environment, apply the app stack, add the DNS records, set the secret values, push, deploy, run the pipeline once on Fargate. Check: `curl -I https://sec.<domain>` with valid TLS, `deploy_smoke.json`, a pipeline run row from Fargate.

### Phase 8: evidence and finish
- README evidence pack (section 13), the GIF, `make readme`, `make bullets`; regenerate every result on a clean commit.
- A subagent checks the repo against "Done means" (section 16); fix what it finds.
- **Check:** `make bullets` output (MISSING only for Phase 7 keys if Phase 7 isn't done), the review table, `DONE.md`.

---

## 16. Done means (final checklist)
- [ ] PROBE.md answers all 8 questions with evidence; any spec change is in DECISIONS.md.
- [ ] Extraction respects 8 req/s and Retry-After, is incremental and idempotent; `backfill.json` written.
- [ ] dbt: all models, snapshot, generic, singular and unit tests; amendment, SCD2 and 52/53-week tests pass; `dbt.json`, `coverage.json`, `crosscheck.json` written.
- [ ] Publish: kill mid-publish, kill in swap and concurrent reads all proven; `publish_test.json` written.
- [ ] Airflow: DAG with mapping, retries, short-circuit, failure callback; `run_once.sh` proven with the production image; `airflow_run.json` written.
- [ ] API: every endpoint and behavior in section 9; Problem Details everywhere; ArchUnit and jqwik pass; Testcontainers suite passes.
- [ ] Web: six pages, generated types with a clean contract check, accessibility checks, unit and Cypress suites pass.
- [ ] CI and deploy workflows written; Terraform for both stacks validates and scans clean; OIDC only, no AWS keys anywhere.
- [ ] Phase 7: Snowflake run with an exact adapter diff; live at `https://sec.<domain>`; `deploy_smoke.json` written.
- [ ] README evidence pack complete; every number generated from `results/`; `make bullets` prints with no MISSING.

---

## 17. Interview prep (answers you should be able to give from your own code)
1. Why flatten JSON in Python instead of the warehouse? (Portable dbt; one tested flattening; both warehouses load the same Parquet.)
2. What do `fy` and `fp` mean in companyfacts, and why don't you use them for periods?
3. How do you get quarterly cash flow when 10-Qs report year-to-date only? How is Q4 derived, and why not for EPS?
4. How do restatements show up, and what does `as_of` return? Why does that matter in finance? (Look-ahead bias in backtests.)
5. What makes a run idempotent, and what happens if the task dies halfway? (Keys per logical date, state updated only after publish.)
6. Walk through the publish. Why `LIKE … INCLUDING ALL`, why one transaction, why `lock_timeout`? What did the kill test prove?
7. Why does the API read Postgres and not Snowflake? What does that cost? (Latency and money vs a second copy and a publish step.)
8. How does the ETag skip the database? Why not `ShallowEtagHeaderFilter`?
9. How does keyset pagination beat OFFSET, and what did the jqwik test check?
10. How does the rate limiter find the client IP safely behind nginx and the ALB? What breaks with two API tasks?
11. Why OIDC instead of AWS keys in GitHub? What does the trust policy restrict?
12. Why a scheduled Fargate task instead of a 24/7 Airflow or MWAA? What do you lose? (The always-on UI and scheduler; you gain a near-zero daily cost.)
13. Why no NAT gateway, and how are the tasks still protected?
14. What did Claude Code write, and how did you check it? (PROGRESS.md, DECISIONS.md, tests and real runs per phase, an independent review against Done means.)
