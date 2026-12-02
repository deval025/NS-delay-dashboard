-- Every train stop joined to its station, the weather in that hour and the
-- calendar. One row per stop. A view: the mart materialises it once.
--
-- Weather is matched on the planned time of the stop (departure, or arrival at
-- the final stop). A stop at 14:23 falls in the KNMI hour ending at 15:00.
with stops as (
    select
        *,
        coalesce(departure_at, arrival_at) as planned_at
    from {{ ref('stg_ns__services') }}
)

select
    s.*,
    date_trunc('hour', s.planned_at) + interval 1 hour as weather_hour,
    st.station_name             as station_name_long,
    st.station_type,
    st.country                  as station_country,
    w.temperature_c,
    w.precipitation_mm,
    w.wind_speed_ms,
    w.wind_gust_ms,
    w.is_fog,
    w.is_rain,
    w.is_snow,
    w.is_thunder,
    w.is_ice,
    c.is_weekend,
    c.is_public_holiday,
    c.is_school_holiday_any_region,
    c.school_regions_on_holiday,
    c.is_working_day
from stops as s
left join {{ ref('stg_ns__stations') }} as st
       on st.station_code = s.station_code
left join {{ ref('int_ns_station__weather_hourly') }} as w
       on w.station_code = s.station_code
      and w.observed_at  = date_trunc('hour', s.planned_at) + interval 1 hour
left join {{ ref('int_calendar__days') }} as c
       on c.calendar_date = s.service_date
