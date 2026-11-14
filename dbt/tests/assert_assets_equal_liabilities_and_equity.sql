-- Assets = LiabilitiesAndStockholdersEquity within 0.5% where both are reported (severity warn; the pass rate goes
-- to results/dbt.json). Liabilities + StockholdersEquity is NOT tested: noncontrolling interests break that identity.
{{ config(severity='warn') }}
select a.cik, a.period_type, a.period_end, a.value as assets, l.value as liabilities_and_equity
from {{ ref('fct_financials') }} a
join {{ ref('fct_financials') }} l
  on l.cik = a.cik and l.period_type = a.period_type and l.period_end = a.period_end
 and l.metric = 'liabilities_and_equity'
where a.metric = 'total_assets'
  and a.value is not null and l.value is not null and a.value <> 0
  and abs(a.value - l.value) / abs(a.value) > 0.005
