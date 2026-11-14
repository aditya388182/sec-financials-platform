-- Final quarter series. Q4 = FY - (Q1 + Q2 + Q3) for additive metrics when no direct Q4 exists; if any input is
-- missing the value stays null. Computed point-in-time, so each version uses only figures filed by then.
-- A fiscal year is identified by its year-end date (fiscal_year_end_date), not the integer label: a company that
-- moves its year end can have two fiscal years ending in one calendar year (DECISIONS.md D-018).
with q123 as (
    select * from {{ ref('int_quarters_q123') }}
),
direct_q4_keys as (
    select distinct cik, metric, fiscal_year_end_date from q123 where fiscal_quarter = 4
),
fy as (
    select a.cik, a.metric, a.fiscal_year, a.fiscal_year_end_date, a.period_end, a.val, a.filed, a.accn, a.form,
           a.tag_used
    from {{ ref('int_annual') }} a
    left join direct_q4_keys k
      on k.cik = a.cik and k.metric = a.metric and k.fiscal_year_end_date = a.fiscal_year_end_date
    where a.additive and k.cik is null
),
fy_keys as (
    -- One FY period end per company/metric/fiscal year: the most recently filed one.
    select cik, metric, fiscal_year, fiscal_year_end_date, period_end
    from (
        select cik, metric, fiscal_year, fiscal_year_end_date, period_end,
               row_number() over (partition by cik, metric, fiscal_year_end_date
                                  order by max(filed) desc, period_end desc) as rn
        from fy group by cik, metric, fiscal_year, fiscal_year_end_date, period_end
    ) t
    where rn = 1
),
fy_v as (
    select f.cik, f.metric, f.fiscal_year_end_date, f.val, f.filed, f.accn, f.form, f.tag_used
    from fy f join fy_keys k on k.cik = f.cik and k.metric = f.metric
                            and k.fiscal_year_end_date = f.fiscal_year_end_date and k.period_end = f.period_end
),
{%- for q in [1, 2, 3] %}
q{{ q }}_v as (
    select q.cik, q.metric, q.fiscal_year_end_date, q.val, q.filed, q.accn, q.form, q.tag_used
    from q123 q join fy_keys k on k.cik = q.cik and k.metric = q.metric and k.fiscal_year_end_date = q.fiscal_year_end_date
    where q.fiscal_quarter = {{ q }}
),
{%- endfor %}
q3_end as (
    select cik, metric, fiscal_year_end_date, max(period_end) as q3_period_end
    from q123 where fiscal_quarter = 3 group by cik, metric, fiscal_year_end_date
),
{{ asof_combine(['fy_v', 'q1_v', 'q2_v', 'q3_v'], ['cik', 'metric', 'fiscal_year_end_date']) }},
derived_q4 as (
    select
        c.cik, c.metric, k.fiscal_year, c.fiscal_year_end_date, 4 as fiscal_quarter,
        cast({{ dbt.dateadd('day', 1, 'e.q3_period_end') }} as date) as period_start,
        k.period_end,
        c.val_0 - (c.val_1 + c.val_2 + c.val_3) as val,
        c.accn, c.form, c.filed,
        c.tag_0 as tag_used,
        true as derived,
        'q4_from_fy' as derivation
    from asof_combined c
    join fy_keys k on k.cik = c.cik and k.metric = c.metric and k.fiscal_year_end_date = c.fiscal_year_end_date
    left join q3_end e on e.cik = c.cik and e.metric = c.metric and e.fiscal_year_end_date = c.fiscal_year_end_date
)
select cik, metric, fiscal_year, fiscal_year_end_date, fiscal_quarter, period_start, period_end, val, accn, form, filed,
       tag_used, derived, derivation
from q123
union all
select cik, metric, fiscal_year, fiscal_year_end_date, fiscal_quarter, period_start, period_end, val, accn, form, filed,
       tag_used, derived, derivation
from derived_q4
