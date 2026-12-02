-- One row per KNMI station per hour.
-- Values describe the hour ENDING at observed_at.
select
    station_id,
    observed_at,
    observed_at_local,
    cast(observed_at_local as date)  as observed_date_local,
    temperature_c,
    precipitation_mm,
    wind_speed_ms,
    wind_gust_ms,
    is_fog,
    is_rain,
    is_snow,
    is_thunder,
    is_ice
from {{ source('knmi', 'knmi_weather_clean') }}
