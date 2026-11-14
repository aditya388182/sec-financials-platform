-- Amendment test (PROBE.md, DECISIONS D-007): Tyson Foods (CIK 100493) restated FY2020 in 10-K/A 0000100493-21-000009.
-- fct_financials holds the amended net income (2,061,000,000); fct_financials_history holds both the original 10-K
-- value (2,140,000,000) and the 10-K/A value.
with cur as (
    select value from {{ ref('fct_financials') }}
    where cik = 100493 and metric = 'net_income' and period_type = 'annual' and period_end = cast('2020-10-03' as date)
),
hist as (
    select
        sum(case when form = '10-K' and value = 2140000000 then 1 else 0 end) as original,
        sum(case when form = '10-K/A' and accn = '0000100493-21-000009' and value = 2061000000 then 1 else 0 end) as amended
    from {{ ref('fct_financials_history') }}
    where cik = 100493 and metric = 'net_income' and period_type = 'annual' and period_end = cast('2020-10-03' as date)
)
select 'current value is not the amended value' as problem from cur where value <> 2061000000
union all
select 'no current row' from (select count(*) as n from cur) c where n <> 1
union all
select 'history misses a version' from hist where original < 1 or amended < 1
