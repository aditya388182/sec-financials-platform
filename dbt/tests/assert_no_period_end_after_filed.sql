-- No look-ahead: no version may describe a period that ends after the date it was filed.
select cik, metric, period_type, period_end, filed, accn
from {{ ref('fct_financials_history') }}
where period_end > filed
