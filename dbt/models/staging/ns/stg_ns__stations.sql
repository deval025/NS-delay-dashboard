select
    upper(code)                  as station_code,
    cast(uic as bigint)          as uic_code,
    name_short,
    name_medium,
    name_long                    as station_name,
    country,
    type                         as station_type,
    cast(geo_lat as double)      as latitude,
    cast(geo_lng as double)      as longitude
from {{ source('ns', 'ns_stations') }}
