-- Q1a. Which Dutch stations have the worst punctuality, and is it improving?
-- Punctual = not cancelled and < 3 min late. Rail services only; stations
-- with at least 20,000 stops a year so small halts don't dominate.
with yearly as (
    select
        f.station_code,
        s.station_name,
        year(f.service_date)              as year,
        count(*)                          as stops,
        avg(f.is_punctual::int)           as punctuality
    from marts.fct_train_stops as f
    join marts.dim_station as s using (station_code)
    where f.is_rail_service
      and s.is_dutch
    group by all
    having count(*) >= 20000
),

ranked as (
    select
        *,
        punctuality
          - lag(punctuality) over (partition by station_code order by year)
                                          as change_vs_last_year,
        rank() over (partition by year order by punctuality) as worst_rank
    from yearly
)

select
    station_code,
    station_name,
    year,
    stops,
    round(100 * punctuality, 1)            as punctuality_pct,
    round(100 * change_vs_last_year, 1)    as change_pct_points,
    worst_rank
from ranked
-- Stations that were among the 15 worst in the latest year, all years shown
where station_code in (
    select station_code from ranked
    where year = (select max(year) from ranked) and worst_rank <= 15
)
order by station_code, year
