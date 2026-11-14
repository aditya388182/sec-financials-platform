-- Latest row per CIK.
with ranked as (
    select
        *,
        row_number() over (partition by cik order by run_date desc) as rn
    from {{ source('raw', 'companies') }}
)
select
    cik,
    name,
    ticker,
    exchange,
    sic,
    sic_description,
    case when sic is not null then substr(sic, 1, 2) end as sic2,
    fiscal_year_end,
    state_of_incorporation,
    run_date
from ranked
where rn = 1
  and cik not in (select cik from {{ ref('excluded_companies') }})
  and cik in (select cik from {{ source('raw', 'universe') }})
