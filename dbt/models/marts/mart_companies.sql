-- Current company profile for serving, with data coverage summary (quarters with revenue, first/last period).
with c as (
    select * from {{ ref('dim_company') }} where is_current
),
f as (
    select cik,
           min(period_end) as first_period_end,
           max(period_end) as last_period_end,
           max(filed) as last_filed,
           count(*) as values_count
    from {{ ref('fct_financials') }}
    group by cik
),
cov as (
    select cik, {{ to_decimal('round(' ~ to_decimal('avg(coverage_pct)', 18, 6) ~ ', 2)', 6, 2) }} as coverage_pct
    from {{ ref('mart_coverage') }}
    group by cik
)
select
    c.cik, c.ticker, c.name, c.exchange, c.sic, c.sic_description, c.sic2, c.fiscal_year_end,
    f.first_period_end, f.last_period_end, f.last_filed, coalesce(f.values_count, 0) as values_count,
    coalesce(cov.coverage_pct, 0) as coverage_pct
from c
left join f on f.cik = c.cik
left join cov on cov.cik = c.cik
