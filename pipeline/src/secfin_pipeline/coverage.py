"""Coverage report (SPEC 6.7) -> results/coverage.json, computed from the warehouse marts."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from secfin_pipeline.settings import Settings
from secfin_pipeline.warehouse import query


def _q(idx: int) -> str:
    return f"{idx // 4}Q{idx % 4 + 1}"


def _pct(num: Any, den: Any) -> float | None:
    return round(100.0 * float(num) / float(den), 2) if den else None


def coverage_report(settings: Settings) -> dict[str, Any]:
    per_metric = query(
        settings,
        """
        select metric, count(*) as companies, sum(quarters_present) as present, sum(quarters_expected) as expected,
               sum(derived_quarters) as derived_quarters,
               sum(case when tag_switched then 1 else 0 end) as companies_with_tag_switch,
               sum(case when quarters_present = 0 then 1 else 0 end) as companies_with_no_quarters,
               min(window_start_idx) as ws, max(window_end_idx) as we
        from marts.mart_coverage group by metric order by metric
    """,
    )
    order = {r["metric"]: r["sort_order"] for r in query(settings, "select metric, sort_order from marts.dim_metric")}
    per_metric.sort(key=lambda r: order.get(r["metric"], 99))
    total_present = sum(int(r["present"]) for r in per_metric)
    total_expected = sum(int(r["expected"]) for r in per_metric)
    switches = query(
        settings,
        """
        select ticker, metric, tags_used from marts.mart_coverage where tag_switched order by metric, ticker
    """,
    )
    companies = query(settings, "select count(*) as n from marts.dim_company where is_current")[0]["n"]
    no_data = query(
        settings,
        """
        select c.cik, c.ticker, c.name from marts.dim_company c
        where c.is_current and not exists (select 1 from marts.fct_financials f where f.cik = c.cik)
        order by c.cik
        """,
    )
    if no_data:
        forms: dict[int, set[str]] = {}
        ciks = ", ".join(str(int(r["cik"])) for r in no_data)
        for f in query(settings, f"select distinct cik, form from staging.stg_facts where cik in ({ciks})"):
            forms.setdefault(int(f["cik"]), set()).add(f["form"])
        for r in no_data:
            seen = ", ".join(sorted(forms.get(int(r["cik"]), set()))) or "no XBRL facts"
            r["forms_with_facts"] = seen
            r["reason"] = (
                f"no 10-K/10-Q facts in the metric tags (facts only from: {seen}); foreign private issuers "
                "report on 20-F/40-F/6-K, which the periodic-forms rule excludes (DECISIONS D-015)"
            )
    excluded = query(settings, "select cik, reason from seeds.excluded_companies order by cik")
    dq = query(settings, "select * from marts.mart_data_quality")[0]
    ws, we = int(per_metric[0]["ws"]), int(per_metric[0]["we"])
    return {
        "warehouse": settings.warehouse,
        "window": {
            "quarters": we - ws + 1,
            "from": _q(ws),
            "to": _q(we),
            "rule": "calendar quarter of (period_end - 45 days); window ends at the last calendar quarter "
            "whose end is at least 60 days before the newest filing",
        },
        "companies": int(companies),
        "universe_coverage_pct": _pct(total_present, total_expected),
        "company_quarters_present": total_present,
        "company_quarters_expected": total_expected,
        "per_metric": [
            {
                "metric": r["metric"],
                "coverage_pct": _pct(r["present"], r["expected"]),
                "company_quarters_present": int(r["present"]),
                "company_quarters_expected": int(r["expected"]),
                "derived_quarters": int(r["derived_quarters"]),
                "companies_with_tag_switch": int(r["companies_with_tag_switch"]),
                "companies_with_no_quarters": int(r["companies_with_no_quarters"]),
            }
            for r in per_metric
        ],
        "tag_switches": {"count": len(switches), "examples": switches[:25]},
        "companies_without_any_financials": no_data,
        "excluded_companies": excluded,
        "data_quality": {k: int(v) if isinstance(v, (int, Decimal)) else v for k, v in dq.items()},
    }


def assets_identity(settings: Settings) -> dict[str, Any]:
    """Pass rate of Assets = LiabilitiesAndStockholdersEquity within 0.5% (the warn-severity singular test)."""
    r = query(
        settings,
        """
        select count(*) as pairs,
               sum(case when abs(a.value - l.value) <= 0.005 * abs(a.value) then 1 else 0 end) as within_n
        from marts.fct_financials a
        join marts.fct_financials l
          on l.cik = a.cik and l.period_type = a.period_type and l.period_end = a.period_end
         and l.metric = 'liabilities_and_equity'
        where a.metric = 'total_assets' and a.value is not null and l.value is not null and a.value <> 0
    """,
    )[0]
    pairs, within = int(r["pairs"]), int(r["within_n"] or 0)
    return {"pairs": pairs, "within_0_5_pct": within, "pass_rate_pct": _pct(within, pairs)}
