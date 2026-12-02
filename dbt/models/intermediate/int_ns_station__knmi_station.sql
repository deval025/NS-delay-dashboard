-- For each Dutch railway station, the nearest KNMI station for each kind of
-- weather variable. Many KNMI stations measure only some variables (e.g. wind
-- only), so the nearest station can differ per variable. A KNMI station is
-- only eligible for a variable if it reported it for >= 90% of the hours in
-- the analysis period.
{{ config(materialized='table') }}

with period_hours as (
    select datediff(
        'hour',
        timestamptz '{{ var("analysis_start") }}',
        timestamptz '{{ var("analysis_end") }}'
    ) as hours
),

coverage as (
    select
        station_id,
        count(temperature_c)    as temperature_hours,
        count(precipitation_mm) as precipitation_hours,
        count(wind_speed_ms)    as wind_hours,
        count(is_rain)          as weather_code_hours
    from {{ ref('stg_knmi__weather') }}
    where observed_at >= timestamptz '{{ var("analysis_start") }}'
      and observed_at <  timestamptz '{{ var("analysis_end") }}'
    group by station_id
),

eligible as (
    -- One row per (KNMI station, variable) it covers well enough
    select k.station_id, k.latitude, k.longitude, v.variable
    from {{ ref('stg_knmi__stations') }} as k
    join coverage as c using (station_id)
    cross join period_hours as p
    cross join lateral (
        values
            ('temperature',   c.temperature_hours),
            ('precipitation', c.precipitation_hours),
            ('wind',          c.wind_hours),
            ('weather_codes', c.weather_code_hours)
    ) as v(variable, hours_reported)
    where v.hours_reported >= 0.9 * p.hours
),

ns_stations as (
    select station_code, latitude, longitude
    from {{ ref('stg_ns__stations') }}
    where country = 'NL'
),

nearest as (
    select
        n.station_code,
        e.variable,
        e.station_id,
        {{ haversine_km('n.latitude', 'n.longitude', 'e.latitude', 'e.longitude') }} as distance_km
    from ns_stations as n
    cross join eligible as e
    qualify row_number() over (
        partition by n.station_code, e.variable
        order by distance_km, e.station_id
    ) = 1
)

select
    station_code,
    max(station_id)  filter (where variable = 'temperature')   as temperature_station_id,
    max(distance_km) filter (where variable = 'temperature')   as temperature_distance_km,
    max(station_id)  filter (where variable = 'precipitation') as precipitation_station_id,
    max(distance_km) filter (where variable = 'precipitation') as precipitation_distance_km,
    max(station_id)  filter (where variable = 'wind')          as wind_station_id,
    max(distance_km) filter (where variable = 'wind')          as wind_distance_km,
    max(station_id)  filter (where variable = 'weather_codes') as weather_codes_station_id,
    max(distance_km) filter (where variable = 'weather_codes') as weather_codes_distance_km
from nearest
group by station_code
