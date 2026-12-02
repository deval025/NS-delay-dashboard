select
    station_id,
    latitude,
    longitude,
    first_observation,
    last_observation,
    observations,
    has_temperature,
    has_precipitation,
    has_wind,
    has_weather_codes
from {{ source('knmi', 'knmi_stations') }}
