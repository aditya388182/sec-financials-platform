-- Former names from each CIK's latest submissions download.
with latest as (
    select cik, max(run_date) as run_date from {{ source('raw', 'companies') }} group by cik
)
select distinct
    f.cik,
    f.name,
    f.from_date,
    f.to_date
from {{ source('raw', 'former_names') }} f
join latest on latest.cik = f.cik and latest.run_date = f.run_date
where f.name is not null and f.to_date is not null
  and f.cik in (select cik from {{ source('raw', 'universe') }})
