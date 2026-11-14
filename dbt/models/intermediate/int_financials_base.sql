-- Every version of every reported (or YTD/Q4-derived) value, in one shape:
-- quarterly durations, annual durations, and instants at quarter ends (quarter) and fiscal year ends (annual).
with q as (
    select cik, metric, 'quarter' as period_type, fiscal_year, fiscal_year_end_date, fiscal_quarter, period_start,
           period_end, val, accn, form, filed, tag_used, derived, derivation
    from {{ ref('int_quarters') }}
),
a as (
    select cik, metric, 'annual' as period_type, fiscal_year, fiscal_year_end_date, cast(null as integer) as fiscal_quarter,
           period_start, period_end, val, accn, form, filed, tag_used, false as derived, 'reported' as derivation
    from {{ ref('int_annual') }}
),
iq as (
    select cik, metric, 'quarter' as period_type, fiscal_year, fiscal_year_end_date, fiscal_quarter, cast(null as date) as period_start,
           period_end, val, accn, form, filed, tag_used, false as derived, 'reported' as derivation
    from {{ ref('int_instants') }}
),
ia as (
    select cik, metric, 'annual' as period_type, fiscal_year, fiscal_year_end_date, cast(null as integer) as fiscal_quarter,
           cast(null as date) as period_start, period_end, val, accn, form, filed, tag_used, false as derived, 'reported' as derivation
    from {{ ref('int_instants') }}
    where fiscal_quarter = 4
)
select * from q
union all select * from a
union all select * from iq
union all select * from ia
