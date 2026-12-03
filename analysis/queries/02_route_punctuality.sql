-- Q1b. Which routes (origin–destination) have the worst punctuality?
-- Routes with at least 1,000 services a year; punctuality measured at all
-- stops of the route. International routes (either end abroad) are ranked
-- separately: they are much less punctual and would otherwise fill the list.
with yearly as (
    select
        f.route_id,
        r.route_name,
        not (o.is_dutch and d.is_dutch)      as is_international,
        year(f.service_date)                 as year,
        count(distinct f.service_id)         as services,
        avg(f.is_punctual::int)              as punctuality,
        avg(f.is_cancelled::int)             as cancellation_rate
    from marts.fct_train_stops as f
    join marts.dim_route as r using (route_id)
    join marts.dim_station as o on o.station_code = r.origin_station_code
    join marts.dim_station as d on d.station_code = r.destination_station_code
    where f.is_rail_service
    group by all
    having count(distinct f.service_id) >= 1000
)

select
    route_id,
    route_name,
    is_international,
    year,
    services,
    round(100 * punctuality, 1)              as punctuality_pct,
    round(100 * cancellation_rate, 1)        as cancellation_pct,
    round(100 * (punctuality - lag(punctuality) over (
        partition by route_id order by year)), 1) as change_pct_points,
    rank() over (partition by year, is_international order by punctuality) as worst_rank
from yearly
qualify worst_rank <= 10
order by is_international, year, worst_rank
