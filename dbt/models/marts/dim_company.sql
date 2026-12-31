-- SCD Type 2 company dimension (valid_from inclusive, valid_to exclusive, null = current).
-- History before the first snapshot comes from SEC formerNames, normalized (DECISIONS.md D-005):
-- former names sorted by `to`; each is valid from the previous one's `to` (the first from its own `from`);
-- consecutive rows with the same name are merged; the first snapshot row starts where the former names end.
with former as (
    select
        cik, name, from_date, to_date,
        row_number() over (partition by cik order by to_date nulls last, from_date nulls last, name) as seq
    from {{ ref('stg_former_names') }}
),
former_chain as (
    select
        cik, name, seq,
        coalesce(lag(to_date) over (partition by cik order by seq), from_date) as valid_from,
        to_date as valid_to
    from former
),
snap as (
    select
        cik, name, ticker, exchange, sic, sic_description, sic2, fiscal_year_end,
        cast(dbt_valid_from as date) as snap_from,
        cast(dbt_valid_to as date) as snap_to,
        row_number() over (partition by cik order by dbt_valid_from) as sseq
    from {{ ref('snap_companies') }}
),
seq_rows as (
    -- former names (ord 1..n) followed by snapshot rows (ord 100000 + sseq)
    select cik, name, cast(null as {{ dbt.type_string() }}) as ticker, cast(null as {{ dbt.type_string() }}) as exchange, cast(null as {{ dbt.type_string() }}) as sic,
           cast(null as {{ dbt.type_string() }}) as sic_description, cast(null as {{ dbt.type_string() }}) as sic2,
           cast(null as {{ dbt.type_string() }}) as fiscal_year_end,
           valid_from, valid_to, seq as ord, 'former_names' as source
    from former_chain
    union all
    select s.cik, s.name, s.ticker, s.exchange, s.sic, s.sic_description, s.sic2, s.fiscal_year_end,
           case when s.sseq = 1
                then coalesce((select max(fc.valid_to) from former_chain fc where fc.cik = s.cik),
                              cast('1900-01-01' as date))
                else s.snap_from end as valid_from,
           s.snap_to as valid_to, 100000 + s.sseq as ord, 'snapshot' as source
    from snap s
),
islands as (
    -- merge consecutive rows with the same name, but only among former names and the first snapshot row
    select
        r.*,
        case when r.ord <= 100001
              and lag(r.name) over (partition by r.cik order by r.ord) = r.name
              and lag(r.ord) over (partition by r.cik order by r.ord) <= 100001
             then 0 else 1 end as starts_island
    from seq_rows r
),
numbered as (
    select i.*, sum(starts_island) over (partition by cik order by ord rows unbounded preceding) as island
    from islands i
),
merged as (
    select
        cik,
        island,
        max(ord) as last_ord,
        min(valid_from) as valid_from,
        -- an island that contains the open snapshot row stays open
        case when max(case when valid_to is null then 1 else 0 end) = 1 then null else max(valid_to) end as valid_to
    from numbered
    group by cik, island
)
select
    cast(n.cik as {{ dbt.type_string() }}) || '-' || cast(m.island as {{ dbt.type_string() }}) as company_sk,
    n.cik,
    n.name,
    n.ticker,
    n.exchange,
    n.sic,
    n.sic_description,
    n.sic2,
    n.fiscal_year_end,
    m.valid_from,
    m.valid_to,
    m.valid_to is null as is_current,
    n.source
from merged m
join numbered n on n.cik = m.cik and n.island = m.island and n.ord = m.last_ord
