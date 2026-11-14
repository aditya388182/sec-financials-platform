-- Join the metric map seed; per company x metric x period, the highest-priority tag present wins (SPEC 6.4).
-- Every version (accn) of the winning tag is kept for history. Only facts from periodic financial-statement filings
-- are used (10-K, 10-Q, amendments, transition reports); 8-K exhibits and proxy tables repeat or recast them
-- (DECISIONS.md D-015). Excluded rows are counted in coverage.
with facts as (
    select * from {{ ref('stg_facts') }}
    where taxonomy = 'us-gaap'
      and form in ({{ "'" ~ var('periodic_forms') | join("', '") ~ "'" }})
),
tag_map as (
    select * from {{ ref('metric_tag_map') }}
),
joined as (
    select
        f.cik,
        m.metric,
        f.tag as tag_used,
        m.priority,
        m.period_type,
        m.additive,
        f.period_start,
        f.period_end,
        f.val,
        f.accn,
        f.form,
        f.filed,
        f.frame
    from facts f
    join tag_map m
      on m.tag = f.tag
     and m.unit = f.unit
    where (m.period_type = 'duration' and f.period_start is not null)
       or (m.period_type = 'instant' and f.period_start is null)
),
best as (
    select
        *,
        min(priority) over (partition by cik, metric, period_start, period_end) as best_priority
    from joined
)
select
    cik, metric, tag_used, priority, period_type, additive,
    period_start, period_end, val, accn, form, filed, frame
from best
where priority = best_priority
