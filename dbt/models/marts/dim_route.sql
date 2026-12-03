-- One row per route (origin–destination pair of a train service).
select
    origin_station_code || '-' || destination_station_code as route_id,
    origin_station_code,
    destination_station_code,
    any_value(o.station_name) || ' – ' || any_value(d.station_name) as route_name,
    count(*)                                                   as service_count,
    round(avg(r.stop_count), 1)                                as avg_stops_per_service
from {{ ref('int_ns_services__routes') }} as r
left join {{ ref('dim_station') }} as o on o.station_code = r.origin_station_code
left join {{ ref('dim_station') }} as d on d.station_code = r.destination_station_code
group by origin_station_code, destination_station_code
