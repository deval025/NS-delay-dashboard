-- Hourly weather at each Dutch railway station, 2023-2025, taken from the
-- nearest suitable KNMI station per variable. One row per station per hour.
-- KNMI values describe the hour ENDING at observed_at.
{{ config(materialized='table') }}

with hours as (
    select hour as observed_at
    from range(
        timestamptz '{{ var("analysis_start") }}' + interval 1 hour,
        timestamptz '{{ var("analysis_end") }}' + interval 1 hour,
        interval 1 hour
    ) as t(hour)
),

weather as (
    select *
    from {{ ref('stg_knmi__weather') }}
    where observed_at >  timestamptz '{{ var("analysis_start") }}'
      and observed_at <= timestamptz '{{ var("analysis_end") }}'
)

select
    m.station_code,
    h.observed_at,
    t.temperature_c,
    p.precipitation_mm,
    w.wind_speed_ms,
    w.wind_gust_ms,
    c.is_fog,
    c.is_rain,
    c.is_snow,
    c.is_thunder,
    c.is_ice
from {{ ref('int_ns_station__knmi_station') }} as m
cross join hours as h
left join weather as t
       on t.station_id = m.temperature_station_id   and t.observed_at = h.observed_at
left join weather as p
       on p.station_id = m.precipitation_station_id and p.observed_at = h.observed_at
left join weather as w
       on w.station_id = m.wind_station_id          and w.observed_at = h.observed_at
left join weather as c
       on c.station_id = m.weather_codes_station_id and c.observed_at = h.observed_at
