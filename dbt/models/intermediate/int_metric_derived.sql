-- Metrics derived from other metrics when the company reports no tag for that period (flagged derived = true):
--   gross_profit      = revenue - cost_of_revenue
--   total_liabilities = liabilities_and_equity - equity including NCI (helper metric _equity_incl_nci)
-- Point-in-time like every derived value.
with base as (
    select * from {{ ref('int_financials_base') }}
),
{%- for target, a, b in [('gross_profit', 'revenue', 'cost_of_revenue'),
                         ('total_liabilities', 'liabilities_and_equity', '_equity_incl_nci')] %}
{{ target }}_have as (
    select distinct cik, period_type, period_end from base where metric = '{{ target }}'
),
{{ target }}_a as (
    select b.cik, b.period_type, b.period_end, b.fiscal_year, b.fiscal_year_end_date, b.fiscal_quarter, b.period_start,
           b.val, b.filed, b.accn, b.form, b.tag_used
    from base b
    left join {{ target }}_have h on h.cik = b.cik and h.period_type = b.period_type and h.period_end = b.period_end
    where b.metric = '{{ a }}' and h.cik is null
),
{{ target }}_b as (
    select b.cik, b.period_type, b.period_end, b.val, b.filed, b.accn, b.form, b.tag_used
    from base b where b.metric = '{{ b }}'
),
{{ target }}_labels as (
    select cik, period_type, period_end, max(fiscal_year) as fiscal_year, max(fiscal_year_end_date) as fiscal_year_end_date,
           max(fiscal_quarter) as fiscal_quarter,
           max(period_start) as period_start
    from {{ target }}_a group by cik, period_type, period_end
),
{%- endfor %}
{{ asof_combine(['gross_profit_a', 'gross_profit_b'], ['cik', 'period_type', 'period_end'], prefix='gp') }},
{{ asof_combine(['total_liabilities_a', 'total_liabilities_b'], ['cik', 'period_type', 'period_end'], prefix='tl') }}
select
    c.cik, 'gross_profit' as metric, c.period_type, l.fiscal_year, l.fiscal_year_end_date, l.fiscal_quarter, l.period_start, c.period_end,
    c.val_0 - c.val_1 as val, c.accn, c.form, c.filed,
    'derived:' || c.tag_0 || '-' || coalesce(c.tag_1, 'missing') as tag_used, true as derived,
    'metric_formula' as derivation
from gp_combined c
join gross_profit_labels l on l.cik = c.cik and l.period_type = c.period_type and l.period_end = c.period_end
union all
select
    c.cik, 'total_liabilities' as metric, c.period_type, l.fiscal_year, l.fiscal_year_end_date, l.fiscal_quarter, l.period_start, c.period_end,
    c.val_0 - c.val_1 as val, c.accn, c.form, c.filed,
    'derived:' || c.tag_0 || '-' || coalesce(c.tag_1, 'missing') as tag_used, true as derived,
    'metric_formula' as derivation
from tl_combined c
join total_liabilities_labels l on l.cik = c.cik and l.period_type = c.period_type and l.period_end = c.period_end
