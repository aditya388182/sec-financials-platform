-- Duration facts classified by length (inclusive days): quarter 80-100, half 170-190, nine_months 260-285,
-- year 350-380; anything else is 'other' (kept here, dropped downstream, counted in coverage).
-- One filing sometimes reports the same period end with two start dates (e.g. J.B. Hunt's 2014 10-Q: Q2 2013 from
-- 2013-04-01 and from 2013-04-04). Per filing, metric, class and period end we keep the start reported by the most
-- filings, then the earliest start (DECISIONS.md D-017).
with d as (
    select
        m.*,
        {{ dbt.datediff('m.period_start', 'm.period_end', 'day') }} + 1 as duration_days
    from {{ ref('int_facts_mapped') }} m
    where m.period_type = 'duration'
),
classified as (
    select
        d.*,
        case
            when d.duration_days between 80 and 100 then 'quarter'
            when d.duration_days between 170 and 190 then 'half'
            when d.duration_days between 260 and 285 then 'nine_months'
            when d.duration_days between 350 and 380 then 'year'
            else 'other'
        end as duration_class
    from d
),
support as (
    select cik, metric, period_start, period_end, count(distinct accn) as filings
    from classified group by cik, metric, period_start, period_end
),
ranked as (
    select
        c.*,
        row_number() over (
            partition by c.cik, c.metric, c.duration_class, c.period_end, c.accn
            order by s.filings desc, c.period_start asc
        ) as rn
    from classified c
    join support s on s.cik = c.cik and s.metric = c.metric and s.period_start = c.period_start
                  and s.period_end = c.period_end
)
select
    r.cik, r.metric, r.tag_used, r.additive, r.period_start, r.period_end, r.duration_days, r.duration_class,
    c.fiscal_year,
    c.fiscal_quarter,
    c.fiscal_year_end_date,
    r.val, r.accn, r.form, r.filed, r.frame
from ranked r
left join {{ ref('int_fiscal_calendar') }} c
  on c.cik = r.cik and c.period_end = r.period_end
where r.rn = 1
