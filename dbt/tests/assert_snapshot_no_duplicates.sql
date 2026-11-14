-- The snapshot can run any number of times without creating duplicate current rows.
select cik, count(*) as current_rows
from {{ ref('snap_companies') }}
where dbt_valid_to is null
group by cik
having count(*) > 1
