-- Every raw stop must reach the fact table exactly once: no row lost or
-- duplicated by the joins in staging, intermediate or marts.
-- Returns a row (and fails) only when the counts differ.
select raw_stops, fact_stops
from (
    select
        (select count(*) from {{ source('ns', 'ns_services') }}) as raw_stops,
        (select count(*) from {{ ref('fct_train_stops') }})      as fact_stops
)
where raw_stops <> fact_stops
