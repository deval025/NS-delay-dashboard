-- One row per disruption. Times are local (Europe/Amsterdam) without offset.
select
    cast(rdt_id as bigint)                    as disruption_id,
    ns_lines,
    rdt_lines,
    rdt_lines_id,
    rdt_station_names                         as station_names,
    -- e.g. "DT, DTCP, SDM": split into rows in the intermediate layer
    upper(replace(rdt_station_codes, ' ', '')) as station_codes,
    cause_nl,
    cause_en,
    statistical_cause_nl,
    statistical_cause_en,
    cause_group,
    cast(start_time as timestamp)             as started_at_local,
    cast(end_time as timestamp)               as ended_at_local,
    cast(duration_minutes as integer)         as duration_min
from {{ source('ns', 'ns_disruptions') }}
