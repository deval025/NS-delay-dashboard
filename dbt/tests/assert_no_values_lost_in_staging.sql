-- Converting text to numbers and timestamps must not turn any value into NULL.
-- Compares non-empty counts in the raw table with the converted columns.
-- Returns one row per column that lost values.
with raw as (
    select
        count("Stop:Arrival time")    as arrival_at,
        count("Stop:Arrival delay")   as arrival_delay_min,
        count("Stop:Departure time")  as departure_at,
        count("Stop:Departure delay") as departure_delay_min,
        count("Stop:RDT-ID")          as stop_id
    from {{ source('ns', 'ns_services') }}
),

staged as (
    select
        count(arrival_at)          as arrival_at,
        count(arrival_delay_min)   as arrival_delay_min,
        count(departure_at)        as departure_at,
        count(departure_delay_min) as departure_delay_min,
        count(stop_id)             as stop_id
    from {{ ref('stg_ns__services') }}
)

select 'arrival_at' as column_name, raw.arrival_at as raw_values, staged.arrival_at as staged_values
from raw, staged where raw.arrival_at <> staged.arrival_at
union all
select 'arrival_delay_min', raw.arrival_delay_min, staged.arrival_delay_min
from raw, staged where raw.arrival_delay_min <> staged.arrival_delay_min
union all
select 'departure_at', raw.departure_at, staged.departure_at
from raw, staged where raw.departure_at <> staged.departure_at
union all
select 'departure_delay_min', raw.departure_delay_min, staged.departure_delay_min
from raw, staged where raw.departure_delay_min <> staged.departure_delay_min
union all
select 'stop_id', raw.stop_id, staged.stop_id
from raw, staged where raw.stop_id <> staged.stop_id
