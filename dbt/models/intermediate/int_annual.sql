-- Annual values: 12-month facts that end on a fiscal year end.
select
    cik, metric, fiscal_year, fiscal_year_end_date, period_start, period_end,
    val, accn, form, filed, tag_used, additive
from {{ ref('int_durations') }}
where duration_class = 'year'
  and fiscal_quarter = 4
