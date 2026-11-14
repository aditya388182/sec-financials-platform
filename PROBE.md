# PROBE.md: Phase 0 SEC probe

Generated evidence: [`docs/probe_evidence.md`](docs/probe_evidence.md), written by `scripts/probe.py` (`make probe`)
on 2026-11-14 against live SEC endpoints with the project client (8 requests/s cap, gzip, User-Agent from env).
Every number below is copied from that generated file. Companies: AAPL (CIK 320193), MSFT (789019),
WMT (104169), META (1326801) and, as the 10-K/A company, **TSN** (Tyson Foods, CIK 100493).

All five endpoints in SPEC 5.1 answered 200 with the documented shapes
(`company_tickers_exchange.json` has fields `cik, name, ticker, exchange`; frames return
`taxonomy, tag, ccp, uom, label, description, pts, data[]` with each row `accn, cik, entityName, loc, start, end, val`;
the filing index is an HTML directory listing).

---

## 1. Field names under `facts → us-gaap → <tag> → units → <unit>`

**Answer:** `start` (durations only), `end`, `val`, `accn`, `fy`, `fp`, `form`, `filed`, `frame` (optional).
Instant facts (balance sheet) have no `start`. `frame` is present on only some rows. As expected.

Evidence (`https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json`, AAPL
`RevenueFromContractWithCustomerExcludingAssessedTax → units → USD`):

```json
{"start": "2025-09-28", "end": "2026-09-26", "val": 478834000000, "accn": "0000320193-26-000026",
 "fy": 2026, "fp": "FY", "form": "10-K", "filed": "2026-11-03", "frame": "CY2026"}
```
Each tag also carries `label` and `description`. Unit keys across the five companies (count of tag × unit pairs): `USD` 2,258, `pure` 162, `shares` 113, `USD/shares` 76, and rare custom units (`Year`, `segment`, `EUR`, …).
The probe counted the distinct key sets across all rows of all five companies; they are exactly the four
combinations of {with/without `start`} × {with/without `frame`} (see evidence, Q1).

## 2. Do `fy`/`fp` describe the fact's period or the filing's?

**Answer: the filing's.** Confirmed. Periods therefore come only from `start`/`end`.

Evidence: AAPL's 10-K `0000320193-26-000026` (filed 2026-11-03) carries three annual revenue facts for three
different fiscal years. All three say `fy: 2026, fp: FY`:

```json
{"start": "2023-10-01", "end": "2024-09-28", "val": 391035000000, "fy": 2026, "fp": "FY", "frame": "CY2024"}
{"start": "2024-09-29", "end": "2025-09-27", "val": 416161000000, "fy": 2026, "fp": "FY", "frame": "CY2025"}
{"start": "2025-09-28", "end": "2026-09-26", "val": 478834000000, "fy": 2026, "fp": "FY", "frame": "CY2026"}
```
Across AAPL: 25,604 fact rows in 74 filings, and **0** filings whose rows carry more than one (fy, fp) pair.
So `fy`/`fp` are attributes of the filing, repeated on every fact it contains. Likewise the AAPL quarter
ended 2024-12-28 (fiscal 2025 Q1) appears with `fy: 2026, fp: Q1`: it is the prior-year comparative inside the
fiscal-2026 Q1 10-Q.

## 3. Do 10-Q facts include both 3-month and YTD durations? Are cash-flow facts in 10-Qs YTD only?

**Answer:** income-statement facts: **yes**, both. Cash flow: **usually YTD only, but not always.**
MSFT reports 3-month operating cash flow in its Q2 and Q3 10-Qs as well as YTD. The rule in `int_quarters`
(a direct quarter fact when present, otherwise YTD differencing) handles both cases, so no rule change is needed.

Evidence: 10-Q facts for each filing's own current period, keyed by the filing's `fp` and the fact's duration:

| Company | Revenue | Operating cash flow |
|---|---|---|
| AAPL | Q1 3m; Q2 3m + 6m; Q3 3m + 9m | Q1 3m; Q2 **6m only**; Q3 **9m only** |
| MSFT | Q1 3m; Q2 3m + 6m; Q3 3m + 9m | Q1 3m; Q2 **3m + 6m**; Q3 **3m + 9m** |
| WMT | same as AAPL | Q1 3m; Q2 6m only; Q3 9m only |
| META | same as AAPL | Q1 3m; Q2 6m only; Q3 9m only |
| TSN | same as AAPL | Q1 3m; Q2 6m only; Q3 9m only |

(The Q1 "3m" cash-flow fact is itself the year-to-date figure.)

## 4. Is Q4 ever reported directly?

**Answer: sometimes, for older years. This contradicts the spec's expectation of "no".** 10-Ks filed up to
2020–2021 contain 3-month facts that end on the fiscal year end: the "selected quarterly financial data" note
(Regulation S-K Item 302(a), which the SEC removed for filings from February 2021). In the five companies' recent
10-Ks there is no such fact, so Q4 must be derived for recent years.

Evidence (10-K rows that are a 3-month period ending on the same date as a 12-month fact in the same filing):

| Company | Tag | Rows | Filed between |
|---|---|---|---|
| AAPL | RevenueFromContractWithCustomerExcludingAssessedTax | 4 | 2019-10-31 … 2020-10-30 |
| AAPL | NetIncomeLoss | 22 | 2010-10-27 … 2020-10-30 |
| MSFT | RevenueFromContractWithCustomerExcludingAssessedTax | 6 | 2018-08-03 … 2020-07-30 |
| WMT | Revenues | 16 | 2013-03-26 … 2020-03-20 |

TSN's restating 10-K/A (filed 2021-02-11) also reports Q4 FY2020 directly
(`OperatingIncomeLoss 2020-06-28 … 2020-10-03`: 10-K 1,012,000,000 → 10-K/A 962,000,000).

**Change:** `int_quarters` treats a 3-month fact ending on a fiscal year end as a *direct* Q4 (`derived = false`)
and derives Q4 = FY − (Q1 + Q2 + Q3) only when no direct Q4 exists. The exact-sum test applies to derived Q4 only.
Recorded in DECISIONS.md (D-003) and SPEC 5.4/6.6.

## 5. What does `frame` contain, and how often? Does it label AAPL's 52/53-week quarters?

**Answer:** `frame` is SEC's calendar-aligned label for the one fact SEC picked to represent a company's period:
`CYyyyy` (annual duration), `CYyyyyQn` (quarter duration), `CYyyyyQnI` (instant). It is on 36–43% of rows:
AAPL 9,931 of 25,507 rows (38.9%), MSFT 42.1%, WMT 36.3%, META 43.3% (rows counted in us-gaap). Duplicates of
the same period re-reported in later filings mostly carry no frame. **Yes, AAPL's 52/53-week quarters are labelled
with the nearest calendar quarter:** all 30 distinct AAPL quarterly revenue periods have a framed row, e.g.

```json
{"start": "2024-09-29", "end": "2024-12-28", "val": 124300000000, "fp": "Q1", "form": "10-Q", "frame": "CY2024Q4"}
{"start": "2025-12-28", "end": "2026-03-28", "val": 111184000000, "fp": "Q2", "form": "10-Q", "frame": "CY2026Q1"}
```
So `frame` is a calendar label, not a fiscal one; fiscal labels come from `int_fiscal_calendar`.
The cross-check (SPEC 6.7) uses only rows that carry a frame.

## 6. Revenue tags across the five companies, and the priority order

| Company | Tags present (first period end → last period end) |
|---|---|
| AAPL | SalesRevenueNet 2007-09-29 → 2018-06-30; Revenues 2016-09-24 → 2018-09-29; RevenueFromContract…ExcludingAssessedTax 2017-09-30 → 2026-09-26 |
| MSFT | Revenues 2007-09-30 → 2010-12-31; SalesRevenueNet 2009-06-30 → 2018-03-31; RevenueFromContract…Excluding 2016-06-30 → 2026-09-30 |
| WMT | SalesRevenueNet 2008-01-31 → 2018-07-31; **Revenues 2008-01-31 → 2026-07-31**; RevenueFromContract…Excluding 2017-01-31 → 2026-07-31 |
| META | Revenues 2010-12-31 → 2018-09-30; RevenueFromContract…Excluding 2016-12-31 → 2026-09-30 |
| TSN | SalesRevenueNet 2008-09-30 → 2018-03-31; Revenues 2016-10-01 → 2026-06-27; RevenueFromContract…Excluding 2022-10-01 → 2026-06-27 |

Where a company reports both `Revenues` and the ASC 606 tag for the same period, the probe compared the values:
AAPL 6 of 6 periods equal, META 12 of 12 equal, TSN 19 of 19 equal, but **WMT 0 of 60 equal: `Revenues` is larger in
all 60** (e.g. 2026-05-01 → 2026-07-31: ASC 606 tag 186,100,000,000 = net sales; `Revenues` 187,937,000,000 = total
revenues including membership and other income, Walmart's reported top line).

**Priority order (changed from the draft):** `Revenues` → `RevenueFromContractWithCustomerExcludingAssessedTax`
→ `RevenueFromContractWithCustomerIncludingAssessedTax` → `SalesRevenueNet`. `Revenues` is the total-revenue
element; the ASC 606 element can be a component of it (WMT). When they are equal the order does not matter.
Recorded in DECISIONS.md (D-004). The AAPL/MSFT switches to the ASC 606 tag in 2017–2018 show up as tag switches
in the coverage report.

## 7. Does submissions include `formerNames` with from/to dates (META)? `fiscalYearEnd`?

**Answer: yes to both.** `https://data.sec.gov/submissions/CIK0001326801.json`:

```json
"name": "Meta Platforms, Inc.", "fiscalYearEnd": "1231",
"formerNames": [{"name": "Facebook Inc", "from": "2005-05-06T04:00:00.000Z", "to": "2021-10-27T04:00:00.000Z"}]
```
`fiscalYearEnd` is MMDD: AAPL `0926`, MSFT `0630`, WMT `0131`, TSN `1003`. For 52/53-week filers it is the
latest year's end date, so labelling needs the ±7-day tolerance.
Two quirks the SCD2 seeding must handle (DECISIONS.md D-005):
- windows can overlap (AAPL: `APPLE COMPUTER INC/ FA` 1997-07-28 → 1997-07-28 sits inside
  `APPLE COMPUTER INC` 1994-01-26 → 2007-01-04);
- the current name can appear as a former name (WMT: `Walmart Inc.` 2018-01-31 → 2026-11-06 while the current name
  is also `Walmart Inc.`).

Submissions also has `tickers`, `exchanges`, `sic`, `sicDescription`, `stateOfIncorporation`, and
`filings.recent` (columnar arrays: accessionNumber, filingDate, reportDate, form, primaryDocument, …) plus
`filings.files` pointing to older pages.

## 8. Timed fetch at 8 requests/s; extrapolation to 500

| Measure | Value |
|---|---|
| Requests (submissions + companyfacts × 5) | 10 |
| Wall time | 1.83 s (0.37 s per company) |
| Extrapolated to 500 companies | 182.6 s (rate floor: 1,000 requests / 8 per s = 125 s) |
| companyfacts size (JSON, decoded) | 2.81 MB (TSN) to 4.94 MB (WMT); mean of the five in the evidence file |
| companyfacts size (gzip on the wire) | 191 KB to 340 KB |
| submissions size (JSON) | 157 KB to 187 KB; about 21–29 KB gzipped |
| Highest requests in any 1-second window, whole probe (69 requests) | 8 (measured from the limiter's schedule; the limiter was later found to allow 9 under thread jitter and was fixed, DECISIONS D-011; the full backfill's figure, measured at send time, is in `results/backfill.json`) |

A full backfill of 500 companies is about 1,000 requests, so a few minutes at 8/s; about 2 GB of JSON
decoded, about 150 MB gzipped.

## 10-K/A company

Large filers in a fixed candidate list (in `scripts/probe.py`) were checked for a 10-K/A in their recent filings,
and their companyfacts for metric-tag facts whose amended value differs from the original 10-K. The one with the most
changed metric facts is **TSN** (Tyson Foods): 10-K/A `0000100493-21-000009`, filed 2021-02-11, restating fiscal 2020
(and the quarterly data of fiscal 2019–2020). Example: `NetIncomeLoss`, fiscal year 2019-09-29 → 2020-10-03:
10-K (filed 2020-11-16) **2,140,000,000** → 10-K/A (filed 2021-02-11) **2,061,000,000**; later 10-Ks repeat 2,061,000,000.
The amendment test uses this value.

## Spec changes from the probe
- Q4 is sometimes reported directly (older 10-Ks): direct Q4 preferred over derived (D-003).
- Revenue tag priority: `Revenues` first (D-004).
- formerNames windows overlap and repeat the current name: normalized when seeding SCD2 (D-005).
- Cash flow is not always YTD-only (MSFT): no rule change, documented (D-006).
