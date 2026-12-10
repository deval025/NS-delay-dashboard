-- One row per train stop. Delays are in minutes. Times carry their UTC offset.
-- Materialised as a table: ~20M rows a year are expensive to re-cast on every query.
{{ config(materialized='table') }}

with source as (
    select
        *,
        -- The same type is spelled several ways ("Stopbus i.p.v. trein" /
        -- "Stopbus ipv trein", "stoptrein" / "Stoptrein")
        replace(
            upper(left("Service:Type", 1)) || substr("Service:Type", 2),
            'i.p.v.', 'ipv'
        ) as train_type_clean
    from {{ source('ns', 'ns_services') }}
),

-- The operator is written 48 ways ("NS"/"ns", "R-net"/"Rnet", numeric codes);
-- the operator_names seed maps each spelling to one name. Spellings missing
-- from the seed keep their raw value (a dbt test warns about them).
operator_names as (
    select raw_operator, operator from {{ ref('operator_names') }}
)

select
    cast("Stop:RDT-ID" as bigint)                         as stop_id,
    cast("Service:RDT-ID" as bigint)                      as service_id,
    cast("Service:Date" as date)                          as service_date,
    train_type_clean                                      as train_type,
    -- Replacement buses, metros and trams run when the track is closed
    not regexp_matches(lower(train_type_clean), 'bus|metro|tram')
                                                          as is_rail_service,
    coalesce(o.operator, "Service:Company")               as operator,
    "Service:Company"                                     as operator_raw,
    cast("Service:Train number" as integer)               as train_number,
    cast("Service:Completely cancelled" as boolean)       as is_service_cancelled,
    cast("Service:Partly cancelled" as boolean)           as is_service_partly_cancelled,
    -- The source fills "Maximum delay" on one stop of each service and puts 0 on
    -- the others, so spread the service's value to all of its stops.
    max(cast("Service:Maximum delay" as integer))
        over (partition by "Service:RDT-ID")              as service_max_delay_min,
    upper("Stop:Station code")                            as station_code,
    "Stop:Station name"                                   as station_name,
    cast("Stop:Arrival time" as timestamptz)              as arrival_at,
    cast("Stop:Arrival delay" as integer)                 as arrival_delay_min,
    cast("Stop:Arrival cancelled" as boolean)             as is_arrival_cancelled,
    cast("Stop:Departure time" as timestamptz)            as departure_at,
    cast("Stop:Departure delay" as integer)               as departure_delay_min,
    cast("Stop:Departure cancelled" as boolean)           as is_departure_cancelled,
    cast("Stop:Platform change" as boolean)               as is_platform_change,
    "Stop:Planned platform"                               as planned_platform,
    "Stop:Actual platform"                                as actual_platform
from source
left join operator_names as o on o.raw_operator = source."Service:Company"
