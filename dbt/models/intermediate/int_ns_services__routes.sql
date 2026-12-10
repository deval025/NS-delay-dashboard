-- One row per train service with its route: the first and last station it
-- calls at (by planned time). A route is an origin–destination pair.
--
-- About 200 services have two stops at the same first or last planned time.
-- stop_id breaks the tie: it follows journey order (99.93% of consecutive
-- stops), and it makes the result the same on every build.
{{ config(materialized='table') }}

select
    service_id,
    arg_min(station_code, [epoch_ms(coalesce(departure_at, arrival_at)), stop_id]) as origin_station_code,
    arg_max(station_code, [epoch_ms(coalesce(arrival_at, departure_at)), stop_id]) as destination_station_code,
    count(*)                                                                       as stop_count
from {{ ref('stg_ns__services') }}
where coalesce(departure_at, arrival_at) is not null
group by service_id
