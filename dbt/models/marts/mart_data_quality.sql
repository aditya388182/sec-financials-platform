-- One row of data-quality counts for the coverage report and the Pipeline Status page.
select
    (select count(*) from {{ source('raw', 'facts') }}) as raw_fact_rows,
    (select count(*) from {{ ref('stg_facts') }}) as facts_in_staging,
    -- a join, not a correlated subquery: BigQuery cannot always de-correlate one nested in a select list
    (select count(*) from {{ source('raw', 'facts') }} r
      join (select cik, max(run_date) as run_date from {{ source('raw', 'facts') }} group by cik) x
        on x.cik = r.cik and x.run_date = r.run_date
      where r.{{ raw_col('end') }} > r.filed)
        as facts_dropped_end_after_filed,
    (select count(*) from {{ ref('stg_facts') }}
      where form not in ({{ "'" ~ var('periodic_forms') | join("', '") ~ "'" }})) as facts_from_non_periodic_forms,
    (select count(*) from {{ ref('int_durations') }} where duration_class = 'other') as durations_other_length,
    (select count(*) from {{ ref('int_fiscal_calendar') }} where fiscal_quarter is null) as period_ends_unlabelled,
    (select count(*) from {{ ref('fct_financials') }}) as fct_financials_rows,
    (select count(*) from {{ ref('fct_financials_history') }}) as fct_financials_history_rows,
    (select count(*) from {{ ref('fct_financials') }} where restated) as restated_values,
    (select count(*) from {{ ref('fct_financials') }} where derived) as derived_values
