-- One row per train stop, 2023–2025: delays, cancellations, the weather in
-- the scheduled hour, and the disruption (if any) active at the station.
-- Join dim_date (service_date), dim_station (station_code) and dim_route
-- (route_id) for attributes.
with primary_disruption as (
    select b.stop_id, b.disruption_id, d.cause_group, d.statistical_cause_en
    from {{ ref('bridge_stop_disruption') }} as b
    join {{ ref('stg_ns__disruptions') }} as d using (disruption_id)
    where b.is_primary
)

select
    -- keys
    s.stop_id,
    s.service_id,
    s.service_date,
    s.station_code,
    r.origin_station_code || '-' || r.destination_station_code as route_id,

    -- service attributes
    s.train_type,
    s.operator,
    s.train_number,
    s.is_rail_service,

    -- time
    s.planned_at,
    timezone('Europe/Amsterdam', s.planned_at)        as planned_at_local,
    hour(timezone('Europe/Amsterdam', s.planned_at))  as planned_hour_local,

    -- performance
    s.arrival_delay_min,
    s.departure_delay_min,
    -- Arrival delay where there is one (all stops but the origin), else departure
    coalesce(s.arrival_delay_min, s.departure_delay_min) as delay_min,
    coalesce(s.is_arrival_cancelled, false)
        or coalesce(s.is_departure_cancelled, false)  as is_cancelled,
    -- NS's own definition: less than 3 minutes late (cancelled stops are not punctual)
    not (coalesce(s.is_arrival_cancelled, false) or coalesce(s.is_departure_cancelled, false))
        and coalesce(s.arrival_delay_min, s.departure_delay_min) < 3
                                                      as is_punctual,
    s.is_platform_change,

    -- weather in the scheduled hour (Dutch stations only)
    s.temperature_c,
    s.precipitation_mm,
    s.wind_speed_ms,
    s.wind_gust_ms,
    s.is_fog,
    s.is_rain,
    s.is_snow,
    s.is_thunder,
    s.is_ice,

    -- disruption active at the station at the scheduled time
    p.disruption_id,
    p.disruption_id is not null                       as is_during_disruption,
    p.cause_group                                     as disruption_cause_group,
    p.statistical_cause_en                            as disruption_cause

from {{ ref('int_ns_stops__enriched') }} as s
left join {{ ref('int_ns_services__routes') }} as r using (service_id)
left join primary_disruption as p using (stop_id)
