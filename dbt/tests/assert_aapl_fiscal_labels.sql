-- 52/53-week test: Apple's fiscal year ends on the last Saturday of September (fiscalYearEnd 0926 in submissions).
-- FY2023 was a 53-week year ending 2023-09-30 whose Q1 had 14 weeks and ended 2022-12-31.
with expected as (
    select cast('2022-12-31' as date) as period_end, 2023 as fy, 1 as fq union all
    select cast('2023-04-01' as date), 2023, 2 union all
    select cast('2023-07-01' as date), 2023, 3 union all
    select cast('2023-09-30' as date), 2023, 4 union all
    select cast('2024-09-28' as date), 2024, 4 union all
    select cast('2025-12-27' as date), 2026, 1 union all
    select cast('2026-03-28' as date), 2026, 2 union all
    select cast('2026-06-27' as date), 2026, 3 union all
    select cast('2026-09-26' as date), 2026, 4
),
actual as (
    select period_end, fiscal_year, fiscal_quarter from {{ ref('int_fiscal_calendar') }} where cik = 320193
)
select e.period_end, e.fy, e.fq, a.fiscal_year, a.fiscal_quarter
from expected e
left join actual a on a.period_end = e.period_end
where a.fiscal_year is null or a.fiscal_year <> e.fy or a.fiscal_quarter <> e.fq
