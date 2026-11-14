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
