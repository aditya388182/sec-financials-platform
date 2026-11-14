-- Fiscal labels for every period end (SPEC 6.6, rule refined in DECISIONS.md D-018).
-- Anchors (fiscal year ends):
--   1. actual fiscal year ends: period ends of the company's 12-month (350-380 day) facts in annual reports; ends
--      within 14 days of each other are one year end (the one reported by the most filings wins);
--   2. outside the range of actual year ends (and for companies without any), the nominal fiscalYearEnd (MMDD)
--      from submissions, tolerating +/- N days for 52/53-week years.
-- A period end belongs to the first anchor on or after (end - N days). Fiscal year = calendar year of
-- (anchor - 7 days), so a 52/53-week year ending in the first days of January is the previous year's.
-- The quarter comes from the distance to the anchor; ends not near a quarter boundary get no label.
{%- set tol = var('fiscal_tolerance_days') %}
{%- set qtol = var('quarter_boundary_tolerance_days') %}
with mapped as (
    select * from {{ ref('int_facts_mapped') }}
),
ends as (
    select distinct cik, period_end from mapped
),
annual_ends as (
    select cik, period_end, count(distinct accn) as filings
    from mapped
    where period_type = 'duration'
      and form in ('10-K', '10-K/A', '10-KT', '10-KT/A')
      and {{ dbt.datediff('period_start', 'period_end', 'day') }} + 1 between 350 and 380
    group by cik, period_end
),
actual_anchors as (
    select a.cik, a.period_end as anchor
    from annual_ends a
    where not exists (
        select 1 from annual_ends b
        where b.cik = a.cik and b.period_end <> a.period_end
          and abs({{ dbt.datediff('a.period_end', 'b.period_end', 'day') }}) <= 14
          and (b.filings > a.filings or (b.filings = a.filings and b.period_end < a.period_end))
    )
),
actual_range as (
    select cik, min(anchor) as first_anchor, max(anchor) as last_anchor from actual_anchors group by cik
),
companies as (
    select
        cik,
        cast(substr(fiscal_year_end, 1, 2) as integer) as fye_month,
        -- 29 Feb does not exist every year; anchor such companies on 28 Feb.
        case when fiscal_year_end = '0229' then 28 else cast(substr(fiscal_year_end, 3, 2) as integer) end as fye_day
    from {{ ref('stg_companies') }}
    where fiscal_year_end is not null and length(fiscal_year_end) = 4
),
offsets as (
    select -1 as yr_offset union all select 0 union all select 1
),
nominal_anchors as (
    select distinct
        e.cik,
        {{ date_from_parts('extract(year from e.period_end) + o.yr_offset', 'c.fye_month', 'c.fye_day') }} as anchor
    from ends e
    join companies c on c.cik = e.cik
    cross join offsets o
),
anchors as (
    select cik, anchor, 'actual' as anchor_source from actual_anchors
    union all
    select n.cik, n.anchor, 'nominal' as anchor_source
    from nominal_anchors n
    left join actual_range r on r.cik = n.cik
    where r.cik is null
       or n.anchor < {{ dbt.dateadd('day', -14, 'r.first_anchor') }}
       or n.anchor > {{ dbt.dateadd('day', 14, 'r.last_anchor') }}
),
picked as (
    select
        e.cik,
        e.period_end,
        a.anchor,
        a.anchor_source,
        {{ dbt.datediff('e.period_end', 'a.anchor', 'day') }} as days_to_anchor,
        row_number() over (partition by e.cik, e.period_end order by a.anchor) as rn
    from ends e
    join anchors a
      on a.cik = e.cik
     and a.anchor >= {{ dbt.dateadd('day', -tol, 'e.period_end') }}
),
labelled as (
    select
        cik,
        period_end,
        anchor as fiscal_year_end_date,
        anchor_source,
        days_to_anchor,
        cast(extract(year from {{ dbt.dateadd('day', -7, 'anchor') }}) as integer) as fiscal_year,
        case
            when days_to_anchor <= {{ tol }} then 4
            else 4 - cast(round(days_to_anchor / 91.3125) as integer)
        end as raw_quarter
    from picked
    where rn = 1
)
select
    cik,
    period_end,
    cast(fiscal_year_end_date as date) as fiscal_year_end_date,
    anchor_source,
    days_to_anchor,
    case when raw_quarter between 1 and 4
          and abs(days_to_anchor - (4 - raw_quarter) * 91.3125) <= {{ qtol }}
         then fiscal_year end as fiscal_year,
    case when raw_quarter between 1 and 4
          and abs(days_to_anchor - (4 - raw_quarter) * 91.3125) <= {{ qtol }}
         then raw_quarter end as fiscal_quarter
from labelled
