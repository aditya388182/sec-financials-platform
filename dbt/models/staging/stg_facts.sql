-- Each companyfacts download is a full snapshot of that company's history, so keep only rows from each CIK's
-- latest run_date, then drop exact duplicates on every column except run_date and source_sha256.
-- Facts whose period ends after the date they were filed are impossible (SEC tagging errors) and are dropped;
-- they are counted in mart_coverage (DECISIONS.md D-014).
with src as (
    select * from {{ source('raw', 'facts') }}
),
latest as (
    select cik, max(run_date) as run_date from src group by cik
),
excluded as (
    select cik from {{ ref('excluded_companies') }}
),
universe as (
    -- companies that left the universe keep old Parquet partitions; they are no longer served (DECISIONS.md D-043)
    select cik from {{ source('raw', 'universe') }}
)
select distinct
    src.cik,
    src.taxonomy,
    src.tag,
    src.unit,
    src.{{ raw_col('start') }} as period_start,
    src.{{ raw_col('end') }} as period_end,
    {{ to_decimal('src.val', 38, 6) }} as val,
    src.accn,
    src.fy as filing_fy,
    src.fp as filing_fp,
    src.form,
    src.filed,
    src.frame
from src
join latest on latest.cik = src.cik and latest.run_date = src.run_date
where src.cik not in (select cik from excluded)
  and src.cik in (select cik from universe)
  and src.{{ raw_col('end') }} <= src.filed
