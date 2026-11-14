-- Latest annual value per company and metric (the screener filters on this).
with a as (
    select f.*,
           row_number() over (partition by cik, metric order by period_end desc, filed desc) as rn
    from {{ ref('fct_financials') }} f
    where period_type = 'annual' and value is not null
)
select a.cik, a.metric, a.fiscal_year, a.fiscal_label, a.period_end, a.value, a.derived, a.accn, a.filed,
       c.ticker, c.name, c.sic2
from a
join {{ ref('dim_company') }} c on c.cik = a.cik and c.is_current
where a.rn = 1
