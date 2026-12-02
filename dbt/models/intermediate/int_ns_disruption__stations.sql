-- One row per disruption per affected station (the source lists stations as
-- a comma-separated string such as "DT,DTCP,SDM").
select
    d.disruption_id,
    trim(code.station_code) as station_code,
    d.started_at_local,
    d.ended_at_local,
    d.duration_min,
    d.cause_group,
    d.statistical_cause_en
from {{ ref('stg_ns__disruptions') }} as d,
     unnest(string_split(d.station_codes, ',')) as code(station_code)
where trim(code.station_code) <> ''
