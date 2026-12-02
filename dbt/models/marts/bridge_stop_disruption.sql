-- Every (train stop, disruption) pair where the stop was scheduled at an
-- affected station while the disruption was active. A stop can fall in
-- several overlapping disruptions; is_primary marks the one that started
-- most recently, which is the one shown on fct_train_stops.
--
-- To keep the range join cheap, disruptions are first expanded to the
-- station-hours they cover (~413k rows for 2023–2025), joined on
-- (station, hour), and then filtered on the exact times.
with stops as (
    select
        stop_id,
        station_code,
        timezone('Europe/Amsterdam', coalesce(departure_at, arrival_at)) as planned_at_local
    from {{ ref('stg_ns__services') }}
    where coalesce(departure_at, arrival_at) is not null
),

disruption_hours as (
    select
        d.disruption_id,
        d.station_code,
        d.started_at_local,
        d.ended_at_local,
        hour
    from {{ ref('int_ns_disruption__stations') }} as d,
         unnest(generate_series(
             date_trunc('hour', d.started_at_local),
             date_trunc('hour', d.ended_at_local),
             interval 1 hour
         )) as t(hour)
    where d.ended_at_local   >= timestamp '{{ var("analysis_start") }}'
      and d.started_at_local <  timestamp '{{ var("analysis_end") }}'
),

matches as (
    select
        s.stop_id,
        h.disruption_id,
        h.started_at_local
    from stops as s
    join disruption_hours as h
      on h.station_code = s.station_code
     and h.hour = date_trunc('hour', s.planned_at_local)
     and s.planned_at_local between h.started_at_local and h.ended_at_local
)

select
    stop_id,
    disruption_id,
    row_number() over (
        partition by stop_id
        order by started_at_local desc, disruption_id desc
    ) = 1 as is_primary
from matches
