-- SCD2 test: META (CIK 1326801) has exactly one current row and the former name Facebook Inc with the dates SEC
-- publishes (2005-05-06 to 2021-10-27); validity windows never overlap for any company.
with meta as (
    select * from {{ ref('dim_company') }} where cik = 1326801
),
overlapping as (
    select a.cik, a.name, a.valid_from, a.valid_to, b.name as other_name
    from {{ ref('dim_company') }} a
    join {{ ref('dim_company') }} b
      on b.cik = a.cik and b.company_sk <> a.company_sk
     and a.valid_from < coalesce(b.valid_to, cast('9999-12-31' as date))
     and b.valid_from < coalesce(a.valid_to, cast('9999-12-31' as date))
     and a.valid_from < coalesce(a.valid_to, cast('9999-12-31' as date))
     and b.valid_from < coalesce(b.valid_to, cast('9999-12-31' as date))
)
select 'META current rows <> 1' as problem from (select count(*) as n from meta where is_current) t where n <> 1
union all
select 'META current name wrong' from meta where is_current and name <> 'Meta Platforms, Inc.'
union all
select 'Facebook Inc window wrong' from (
    select count(*) as n from meta
    where name = 'Facebook Inc' and valid_from = cast('2005-05-06' as date) and valid_to = cast('2021-10-27' as date)
) t where n <> 1
union all
select 'overlap: ' || cast(cik as {{ dbt.type_string() }}) || ' ' || name || ' / ' || other_name from overlapping
union all
select 'more than one current row: ' || cast(cik as {{ dbt.type_string() }})
from {{ ref('dim_company') }} where is_current group by cik having count(*) > 1
