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

**7a Snowflake (B-1)**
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
