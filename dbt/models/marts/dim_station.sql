-- One row per station code that appears in the station list or in the
-- services data. About 40 codes (metro stops, some foreign stations) only
-- appear in the services data; they have no coordinates.
with listed as (
    select
        station_code,
        station_name,
        name_short,
        country,
        station_type,
        latitude,
        longitude,
        true as is_in_station_list
    from {{ ref('stg_ns__stations') }}
),

unlisted_names as (
    -- A code can appear under several names (e.g. LAND: "Landeck-Zams" and
    -- "Venezia Santa Lucia"); keep the most used one, ties alphabetically,
    -- so every build gives the same answer.
    select station_code, station_name, count(*) as stops
    from {{ ref('stg_ns__services') }}
    where station_code not in (select station_code from listed)
    group by station_code, station_name
    qualify row_number() over (
        partition by station_code order by stops desc, station_name
    ) = 1
),

unlisted as (
    select
        station_code,
        station_name,
        null::varchar           as name_short,
        null::varchar           as country,
        null::varchar           as station_type,
        null::double            as latitude,
        null::double            as longitude,
        false                   as is_in_station_list
    from unlisted_names
)

select
    s.*,
    s.country = 'NL'                as is_dutch,
    k.temperature_station_id,
    k.temperature_distance_km,
    k.precipitation_station_id,
    k.precipitation_distance_km,
    k.wind_station_id,
    k.wind_distance_km,
    k.weather_codes_station_id,
    k.weather_codes_distance_km
from (select * from listed union all select * from unlisted) as s
left join {{ ref('int_ns_station__knmi_station') }} as k using (station_code)
