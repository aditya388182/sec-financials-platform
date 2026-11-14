-- One row per company-quarter: the 12 metrics side by side, margins, growth and rank within the 2-digit SIC.
-- Calendar quarter = the quarter containing (period_end - 45 days), i.e. the one the fiscal quarter mostly covers.
with f as (
    select * from {{ ref('fct_financials') }} where period_type = 'quarter'
),
companies as (
    select cik, sic2 from {{ ref('dim_company') }} where is_current
),
wide as (
    select
        cik, fiscal_year, fiscal_quarter, period_end,
        max(case when metric = 'revenue' then value end) as revenue,
        max(case when metric = 'cost_of_revenue' then value end) as cost_of_revenue,
        max(case when metric = 'gross_profit' then value end) as gross_profit,
        max(case when metric = 'operating_income' then value end) as operating_income,
        max(case when metric = 'net_income' then value end) as net_income,
        max(case when metric = 'eps_diluted' then value end) as eps_diluted,
        max(case when metric = 'total_assets' then value end) as total_assets,
        max(case when metric = 'total_liabilities' then value end) as total_liabilities,
        max(case when metric = 'stockholders_equity' then value end) as stockholders_equity,
        max(case when metric = 'liabilities_and_equity' then value end) as liabilities_and_equity,
        max(case when metric = 'cash' then value end) as cash,
        max(case when metric = 'operating_cash_flow' then value end) as operating_cash_flow
    from f
    group by cik, fiscal_year, fiscal_quarter, period_end
),
dated as (
    select
        w.*,
        cast(extract(year from {{ dbt.dateadd('day', -45, 'w.period_end') }}) as integer) as calendar_year,
        cast(extract(quarter from {{ dbt.dateadd('day', -45, 'w.period_end') }}) as integer) as calendar_quarter,
        c.sic2,
        lag(w.revenue) over (partition by w.cik, w.fiscal_quarter order by w.fiscal_year) as rev_prev_year,
        lag(w.fiscal_year) over (partition by w.cik, w.fiscal_quarter order by w.fiscal_year) as prev_year,
        lag(w.revenue) over (partition by w.cik order by w.period_end) as rev_prev_q,
        lag(w.fiscal_year * 4 + w.fiscal_quarter) over (partition by w.cik order by w.period_end) as prev_q_index
    from wide w
    left join companies c on c.cik = w.cik
)
select
    cik,
    fiscal_year,
    fiscal_quarter,
    'FY' || cast(fiscal_year as varchar) || ' Q' || cast(fiscal_quarter as varchar) as fiscal_label,
    period_end,
    calendar_year,
    calendar_quarter,
    sic2,
    revenue, cost_of_revenue, gross_profit, operating_income, net_income, eps_diluted,
    total_assets, total_liabilities, stockholders_equity, liabilities_and_equity, cash, operating_cash_flow,
    cast(round(gross_profit / nullif(revenue, 0), 6) as decimal(18, 6)) as gross_margin,
    cast(round(operating_income / nullif(revenue, 0), 6) as decimal(18, 6)) as operating_margin,
    cast(round(net_income / nullif(revenue, 0), 6) as decimal(18, 6)) as net_margin,
    case when prev_year = fiscal_year - 1
         then cast(round((revenue - rev_prev_year) / nullif(abs(rev_prev_year), 0), 6) as decimal(18, 6)) end
        as revenue_yoy,
    case when prev_q_index = fiscal_year * 4 + fiscal_quarter - 1
         then cast(round((revenue - rev_prev_q) / nullif(abs(rev_prev_q), 0), 6) as decimal(18, 6)) end
        as revenue_qoq,
    case when revenue is not null and sic2 is not null
         then rank() over (partition by sic2, calendar_year, calendar_quarter,
                                        case when revenue is null then 1 else 0 end
                           order by revenue desc) end as revenue_rank_in_sic2,
    count(revenue) over (partition by sic2, calendar_year, calendar_quarter) as companies_in_sic2_quarter
from dated
