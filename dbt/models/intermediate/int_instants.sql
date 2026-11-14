-- Balance-sheet values at each labelled period end (quarter ends; Q4 = fiscal year end).
select
    m.cik, m.metric, m.tag_used, m.period_end,
    c.fiscal_year, c.fiscal_quarter, c.fiscal_year_end_date,
    m.val, m.accn, m.form, m.filed, m.frame
from {{ ref('int_facts_mapped') }} m
join {{ ref('int_fiscal_calendar') }} c
  on c.cik = m.cik and c.period_end = m.period_end
where m.period_type = 'instant'
  and c.fiscal_quarter is not null
