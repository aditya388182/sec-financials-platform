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
