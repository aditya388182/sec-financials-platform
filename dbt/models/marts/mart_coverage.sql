-- Per company and metric: quarters present out of the last N calendar quarters, tags used, tag switches,
-- derived counts. The window ends at the latest calendar quarter whose end is at least 60 days before the newest
-- filing in the data (so every company had time to file it).
{%- set n = var('coverage_quarters') %}
with f as (
    select * from {{ ref('fct_financials') }} where period_type = 'quarter'
),
ref_date as (
    select {{ dbt.dateadd('day', -60, 'max(filed)') }} as d from {{ ref('fct_financials_history') }}
),
window_bounds as (
    select
        (cast(extract(year from d) as integer) * 4 + cast(extract(quarter from d) as integer) - 1) - 1 as end_idx
    from ref_date
),
fq as (
    select
        f.*,
        cast(extract(year from {{ dbt.dateadd('day', -45, 'f.period_end') }}) as integer) * 4
          + cast(extract(quarter from {{ dbt.dateadd('day', -45, 'f.period_end') }}) as integer) - 1 as cal_idx
    from f
),
companies as (
    select cik, ticker, name from {{ ref('dim_company') }} where is_current
),
metrics as (
    select metric from {{ ref('dim_metric') }}
),
grid as (
    select c.cik, c.ticker, c.name, m.metric from companies c cross join metrics m
),
in_window as (
    select fq.cik, fq.metric, fq.cal_idx, fq.value, fq.derived, fq.tag_used
    from fq cross join window_bounds w
    where fq.cal_idx between w.end_idx - {{ n - 1 }} and w.end_idx
),
present as (
    select
        cik, metric,
        count(distinct case when value is not null then cal_idx end) as quarters_present,
        sum(case when derived and value is not null then 1 else 0 end) as derived_quarters
    from in_window group by cik, metric
),
tags as (
    select cik, metric, count(distinct tag_used) as distinct_tags
    from {{ ref('fct_financials_history') }}
    where tag_used not like 'derived:%'
    group by cik, metric
),
tag_list as (
    select cik, metric, {{ dbt.listagg('tag_used', "', '", "order by tag_used") }} as tags_used
    from (select distinct cik, metric, tag_used from {{ ref('fct_financials_history') }}) t
    group by cik, metric
)
select
    g.cik,
    g.ticker,
    g.name,
    g.metric,
    coalesce(p.quarters_present, 0) as quarters_present,
    {{ n }} as quarters_expected,
    cast(round(100.0 * coalesce(p.quarters_present, 0) / {{ n }}, 2) as decimal(6, 2)) as coverage_pct,
    coalesce(p.derived_quarters, 0) as derived_quarters,
    coalesce(t.distinct_tags, 0) as distinct_tags,
    coalesce(t.distinct_tags, 0) > 1 as tag_switched,
    tl.tags_used,
    (select end_idx from window_bounds) - {{ n - 1 }} as window_start_idx,
    (select end_idx from window_bounds) as window_end_idx
from grid g
left join present p on p.cik = g.cik and p.metric = g.metric
left join tags t on t.cik = g.cik and t.metric = g.metric
left join tag_list tl on tl.cik = g.cik and tl.metric = g.metric
