-- Quarter series before Q4 derivation: a direct 3-month fact when one exists for the fiscal quarter (any version),
-- otherwise the YTD-derived value. Direct Q4 facts (older 10-Ks, DECISIONS.md D-003) are included here.
with direct as (
    select
        cik, metric, fiscal_year, fiscal_year_end_date, fiscal_quarter, period_start, period_end,
        val, accn, form, filed, tag_used, false as derived, 'reported' as derivation
    from {{ ref('int_durations') }}
    where duration_class = 'quarter' and fiscal_quarter is not null
),
direct_keys as (
    select distinct cik, metric, fiscal_year_end_date, fiscal_quarter from direct
),
ytd as (
    select y.*
    from {{ ref('int_quarters_ytd') }} y
    left join direct_keys k
      on k.cik = y.cik and k.metric = y.metric and k.fiscal_year_end_date = y.fiscal_year_end_date and k.fiscal_quarter = y.fiscal_quarter
    where k.cik is null
)
select * from direct
union all
select cik, metric, fiscal_year, fiscal_year_end_date, fiscal_quarter, period_start, period_end, val, accn, form, filed,
       tag_used, derived, derivation
from ytd
