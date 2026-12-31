-- Every version of every value: company x metric x period_type x period_end x accn, with filed, form,
-- tag_used and derived. "As of D" = the latest version with filed <= D (SPEC 3, decision 6).
--
-- period_end is canonical per company and fiscal period: companies re-date the same fiscal quarter across filings
-- (Deere's older filings say 2016-10-31, later ones 2016-10-30 for the same 52/53-week quarter), so the end date
-- used by the most recent filing for that fiscal period wins; each version keeps its reported_period_end
-- (DECISIONS.md D-019). A fiscal period is identified by its fiscal_year_end_date and quarter.
with base as (
    select * from {{ ref('int_financials_base') }} where substr(metric, 1, 1) <> '_'
),
derived as (
    select * from {{ ref('int_metric_derived') }}
),
unioned as (
    select cik, metric, period_type, fiscal_year, fiscal_year_end_date, fiscal_quarter, period_start, period_end,
           val, accn, form, filed, tag_used, derived, derivation
    from base
    union all
    select cik, metric, period_type, fiscal_year, fiscal_year_end_date, fiscal_quarter, period_start, period_end,
           val, accn, form, filed, tag_used, derived, derivation
    from derived
),
period_ends as (
    select
        cik, period_type, fiscal_year_end_date, coalesce(fiscal_quarter, 0) as fq, period_end,
        max(filed) as last_filed,
        count(*) as versions
    from unioned
    group by cik, period_type, fiscal_year_end_date, coalesce(fiscal_quarter, 0), period_end
),
canonical as (
    select cik, period_type, fiscal_year_end_date, fq, period_end as canonical_end
    from (
        select p.*,
               row_number() over (partition by cik, period_type, fiscal_year_end_date, fq
                                  order by last_filed desc, versions desc, period_end desc) as rn
        from period_ends p
    ) t
    where rn = 1
),
canonicalized as (
    select
        u.*,
        c.canonical_end,
        -- one version per filing and fiscal period: prefer the row dated like the canonical end
        row_number() over (
            partition by u.cik, u.metric, u.period_type, u.fiscal_year_end_date, coalesce(u.fiscal_quarter, 0), u.accn
            order by case when u.period_end = c.canonical_end then 0 else 1 end, u.period_end desc,
                     u.period_start desc
        ) as rn
    from unioned u
    join canonical c
      on c.cik = u.cik and c.period_type = u.period_type and c.fiscal_year_end_date = u.fiscal_year_end_date
     and c.fq = coalesce(u.fiscal_quarter, 0)
)
select
    cik,
    metric,
    period_type,
    fiscal_year,
    fiscal_year_end_date,
    fiscal_quarter,
    case when period_type = 'annual' then 'FY' || cast(fiscal_year as {{ dbt.type_string() }})
         else 'FY' || cast(fiscal_year as {{ dbt.type_string() }}) || ' Q' || cast(fiscal_quarter as {{ dbt.type_string() }}) end as fiscal_label,
    period_start,
    canonical_end as period_end,
    period_end as reported_period_end,
    {{ to_decimal('val', 38, 6) }} as value,
    accn,
    form,
    filed,
    tag_used,
    derived,
    derivation
from canonicalized
where rn = 1
