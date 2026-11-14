-- For additive metrics, Q1 + Q2 + Q3 + derived Q4 equals FY exactly. Applies to Q4 derived as FY - (Q1+Q2+Q3)
-- (derivation = 'q4_from_fy'); a direct Q4 is SEC's figure, and a metric-formula Q4 (gross profit = revenue - cost)
-- inherits its inputs (DECISIONS.md D-016).
with q as (
    select * from {{ ref('fct_financials') }} where period_type = 'quarter'
),
q4 as (
    select * from q where fiscal_quarter = 4 and derivation = 'q4_from_fy' and value is not null
),
sums as (
    select q4.cik, q4.metric, q4.fiscal_year, q4.fiscal_year_end_date, q4.value as q4_value,
           sum(case when q.fiscal_quarter in (1, 2, 3) then q.value end) as q123,
           count(case when q.fiscal_quarter in (1, 2, 3) then 1 end) as n
    from q4
    join q on q.cik = q4.cik and q.metric = q4.metric and q.fiscal_year_end_date = q4.fiscal_year_end_date
    group by q4.cik, q4.metric, q4.fiscal_year, q4.fiscal_year_end_date, q4.value
)
select s.*, a.value as fy_value
from sums s
join {{ ref('fct_financials') }} a
  on a.cik = s.cik and a.metric = s.metric and a.period_type = 'annual'
 and a.fiscal_year_end_date = s.fiscal_year_end_date
join {{ ref('dim_metric') }} m on m.metric = s.metric and m.additive
where s.n <> 3 or s.q123 + s.q4_value <> a.value
