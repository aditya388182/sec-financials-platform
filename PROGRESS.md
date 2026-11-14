# PROGRESS.md

If context is lost: re-read this file, then SPEC.md section 15, then continue with "Next".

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
  0 retries, 0 × 429, **max_requests_in_any_1s_window = 8**, wall 195.2 s, 1.84 GB JSON → 127 MB gzip raw → 7.7 MB Parquet.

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
