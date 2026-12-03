-- One row per train service with its route: the first and last station it
-- calls at (by planned time). A route is an origin–destination pair.
{{ config(materialized='table') }}

select
    service_id,
    arg_min(station_code, coalesce(departure_at, arrival_at)) as origin_station_code,
    arg_max(station_code, coalesce(arrival_at, departure_at)) as destination_station_code,
    count(*)                                                 as stop_count
from {{ ref('stg_ns__services') }}
where coalesce(departure_at, arrival_at) is not null
group by service_id
