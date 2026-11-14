with latest as (
    select cik, max(run_date) as run_date from {{ source('raw', 'filings') }} group by cik
)
select distinct
    f.cik,
    f.accn,
    f.form,
    f.filing_date,
    f.report_date,
    f.primary_document
from {{ source('raw', 'filings') }} f
join latest on latest.cik = f.cik and latest.run_date = f.run_date
where f.cik in (select cik from {{ source('raw', 'universe') }})
