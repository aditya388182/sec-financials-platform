-- Quarters derived from consecutive year-to-date facts that share a start date (SPEC 6.6):
--   Q2 = H1 - Q1,  Q3 = 9M - H1   (additive metrics only; EPS is never differenced)
-- Every version is computed point-in-time with asof_combine.
with d as (
    select * from {{ ref('int_durations') }}
    where additive and fiscal_quarter is not null
),
q1 as (select * from d where duration_class = 'quarter' and fiscal_quarter = 1),
h1 as (select * from d where duration_class = 'half' and fiscal_quarter = 2),
m9 as (select * from d where duration_class = 'nine_months' and fiscal_quarter = 3),
support as (
    -- how many filings report each YTD period; used to pick between conflicting earlier periods
    select cik, metric, period_start, period_end, count(distinct accn) as filings, min(filed) as first_filed
    from d group by cik, metric, period_start, period_end
),
candidate_pairs as (
    -- later YTD (L) and the earlier YTD (E) with the same start
    select distinct
        l.cik, l.metric, l.fiscal_year, l.fiscal_year_end_date, 2 as fiscal_quarter, l.period_start as ytd_start,
        e.period_end as prev_end, l.period_end
    from h1 l join q1 e on e.cik = l.cik and e.metric = l.metric and e.period_start = l.period_start
    union all
    select distinct
        l.cik, l.metric, l.fiscal_year, l.fiscal_year_end_date, 3 as fiscal_quarter, l.period_start as ytd_start,
        e.period_end as prev_end, l.period_end
    from m9 l join h1 e on e.cik = l.cik and e.metric = l.metric and e.period_start = l.period_start
),
pairs as (
    -- Several earlier periods can share a start when a later filing mis-tags a date (e.g. ADI's 2012 10-K reports
    -- its FY2011 Q1 as ending 2011-02-04 instead of 2011-01-29). Keep the earlier period reported by the most
    -- filings, then the first filed (DECISIONS.md D-017).
    select cik, metric, fiscal_year, fiscal_year_end_date, fiscal_quarter, ytd_start, prev_end, period_end
    from (
        select
            p.*,
            row_number() over (
                partition by p.cik, p.metric, p.fiscal_year_end_date, p.fiscal_quarter, p.ytd_start, p.period_end
                order by s.filings desc, s.first_filed asc, p.prev_end asc
            ) as rn
        from candidate_pairs p
        join support s on s.cik = p.cik and s.metric = p.metric and s.period_start = p.ytd_start
                      and s.period_end = p.prev_end
    ) ranked
    where rn = 1
),
later_versions as (
    select p.cik, p.metric, p.fiscal_year, p.fiscal_year_end_date, p.fiscal_quarter, p.prev_end, p.period_end,
           x.val, x.filed, x.accn, x.form, x.tag_used
    from pairs p
    join d x on x.cik = p.cik and x.metric = p.metric and x.period_start = p.ytd_start and x.period_end = p.period_end
),
earlier_versions as (
    select p.cik, p.metric, p.fiscal_year, p.fiscal_year_end_date, p.fiscal_quarter, p.prev_end, p.period_end,
           x.val, x.filed, x.accn, x.form, x.tag_used
    from pairs p
    join d x on x.cik = p.cik and x.metric = p.metric and x.period_start = p.ytd_start and x.period_end = p.prev_end
),
{{ asof_combine(['later_versions', 'earlier_versions'],
                ['cik', 'metric', 'fiscal_year', 'fiscal_year_end_date', 'fiscal_quarter', 'prev_end', 'period_end']) }}
select
    cik,
    metric,
    fiscal_year,
    fiscal_year_end_date,
    fiscal_quarter,
    cast({{ dbt.dateadd('day', 1, 'prev_end') }} as date) as period_start,
    period_end,
    val_0 - val_1 as val,
    accn,
    form,
    filed,
    case when tag_1 is null or tag_0 = tag_1 then tag_0 else tag_0 || '-' || tag_1 end as tag_used,
    true as derived,
    'ytd_difference' as derivation
from asof_combined
