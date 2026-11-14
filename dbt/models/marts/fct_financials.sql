-- One row per company x metric x period_type x period_end: the latest filed version wins.
-- restated = an earlier version had a different value; first_reported_value keeps the original figure.
with h as (
    select * from {{ ref('fct_financials_history') }}
),
ranked as (
    select
        h.*,
        row_number() over (partition by cik, metric, period_type, period_end order by filed desc, accn desc) as rn_latest,
        row_number() over (partition by cik, metric, period_type, period_end order by filed asc, accn asc) as rn_first
    from h
),
agg as (
    select
        cik, metric, period_type, period_end,
        count(*) as version_count,
        min(value) as min_value,
        max(value) as max_value,
        min(filed) as first_filed
    from h
    group by cik, metric, period_type, period_end
)
select
    l.cik,
    l.metric,
    l.period_type,
    l.fiscal_year,
    l.fiscal_year_end_date,
    l.fiscal_quarter,
    l.fiscal_label,
    l.period_start,
    l.period_end,
    l.value,
    l.accn,
    l.form,
    l.filed,
    l.tag_used,
    l.derived,
    l.derivation,
    coalesce(a.min_value <> a.max_value, false) as restated,
    f.value as first_reported_value,
    a.first_filed,
    a.version_count
from ranked l
join agg a on a.cik = l.cik and a.metric = l.metric and a.period_type = l.period_type and a.period_end = l.period_end
join ranked f on f.cik = l.cik and f.metric = l.metric and f.period_type = l.period_type and f.period_end = l.period_end
             and f.rn_first = 1
where l.rn_latest = 1
