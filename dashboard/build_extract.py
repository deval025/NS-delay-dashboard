"""Build the small Parquet extract the Streamlit dashboard reads.

The full fact table (~65M rows) is too big to ship, so this aggregates the
marts into a few small tables. Each one stores COUNTS (stops, punctual,
cancelled, ...) per year rather than rates, so the app can filter by year and
recompute percentages correctly.

Reads  : marts schema in project.duckdb (run `dbt build` first)
Writes : dashboard/data/*.parquet   (committed; a few hundred KB in total)

Usage: uv run dashboard/build_extract.py
"""

import logging
import os
from pathlib import Path

import duckdb

# Logging: timestamp, level and script name on every line (set LOG_LEVEL=DEBUG for more detail)
logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("build_extract")


PROJECT_DIR = Path(__file__).resolve().parents[1]
OUT_DIR = PROJECT_DIR / "dashboard" / "data"
DATA_DIR = Path(os.environ.get("NS_DATA_DIR", PROJECT_DIR / "data"))
DB_PATH = DATA_DIR / "project.duckdb"

# Rail services only throughout (no replacement buses/metros/trams)
EXTRACTS = {
    # Per station per year, with coordinates for the map
    "station_year": """
        select
            f.station_code,
            s.station_name,
            s.latitude,
            s.longitude,
            coalesce(s.is_dutch, false)                 as is_dutch,
            year(f.service_date)                        as year,
            count(*)                                    as stops,
            count(*) filter (where f.is_punctual)       as punctual,
            count(*) filter (where f.is_cancelled)      as cancelled,
            sum(f.delay_min) filter (where not f.is_cancelled) as delay_minutes
        from marts.fct_train_stops as f
        join marts.dim_station as s using (station_code)
        where f.is_rail_service
        group by all
    """,

    # Per route per year
    "route_year": """
        select
            f.route_id,
            r.route_name,
            not (coalesce(o.is_dutch, false) and coalesce(d.is_dutch, false)) as is_international,
            year(f.service_date)                        as year,
            count(distinct f.service_id)                as services,
            count(*)                                    as stops,
            count(*) filter (where f.is_punctual)       as punctual,
            count(*) filter (where f.is_cancelled)      as cancelled
        from marts.fct_train_stops as f
        join marts.dim_route   as r using (route_id)
        join marts.dim_station as o on o.station_code = r.origin_station_code
        join marts.dim_station as d on d.station_code = r.destination_station_code
        where f.is_rail_service
        group by all
    """,

    # National trend per month
    "month": """
        select
            date_trunc('month', service_date)::date     as month,
            year(service_date)                          as year,
            count(*)                                    as stops,
            count(*) filter (where is_punctual)         as punctual,
            count(*) filter (where is_cancelled)        as cancelled
        from marts.fct_train_stops
        where is_rail_service
        group by all
    """,

    # Hour of day x type of day x year
    "hour_daytype": """
        select
            year(f.service_date)                        as year,
            f.planned_hour_local                        as hour,
            case when d.is_working_day and not coalesce(d.is_school_holiday_any_region, false)
                      then 'working day'
                 when d.is_working_day then 'working day (school holiday)'
                 else 'weekend / public holiday' end    as day_type,
            count(*)                                    as stops,
            count(*) filter (where f.is_punctual)       as punctual,
            count(*) filter (where f.is_cancelled)      as cancelled
        from marts.fct_train_stops as f
        join marts.dim_date as d on d.calendar_date = f.service_date
        where f.is_rail_service and f.planned_hour_local is not null
        group by all
    """,

    # Weather condition x year; 'Normal weather' rows are the baseline
    "weather": """
        -- First collapse stops to one row per combination of weather buckets
        -- (a few hundred rows a year), then split into one row per factor.
        with buckets as (
            select
                year(service_date) as year,
                case when precipitation_mm = 0 then '0 dry'
                     when precipitation_mm < 1 then '1 light (<1 mm/h)'
                     when precipitation_mm < 4 then '2 moderate (1–4 mm/h)'
                     else '3 heavy (>=4 mm/h)' end            as rain,
                case when wind_gust_ms < 10 then '0 calm (<10 m/s)'
                     when wind_gust_ms < 15 then '1 breezy (10–15 m/s)'
                     when wind_gust_ms < 20 then '2 strong (15–20 m/s)'
                     else '3 storm (>=20 m/s)' end             as wind,
                case when temperature_c < -5 then '0 hard frost (<-5 °C)'
                     when temperature_c < 0 then '1 frost (-5–0 °C)'
                     when temperature_c < 25 then '2 normal (0–25 °C)'
                     when temperature_c < 30 then '3 warm (25–30 °C)'
                     else '4 hot (>=30 °C)' end               as temperature,
                case when is_snow then '1 snow' else '0 no snow' end as snow,
                case when precipitation_mm = 0 and wind_gust_ms < 10
                      and temperature_c between 0 and 25
                      and not coalesce(is_snow, false)
                     then '0 normal' end                       as normal,
                count(*)                                       as stops,
                count(*) filter (where not is_punctual)        as delayed
            from marts.fct_train_stops
            where is_rail_service
              and temperature_c is not null
              and precipitation_mm is not null
              and wind_gust_ms is not null
            group by all
        ),
        factors as (
            select year, 'Rain' as factor, rain as level_key, stops, delayed from buckets
            union all
            select year, 'Wind gusts', wind, stops, delayed from buckets
            union all
            select year, 'Temperature', temperature, stops, delayed from buckets
            union all
            select year, 'Snow', snow, stops, delayed from buckets
            union all
            select year, 'Normal weather', normal, stops, delayed from buckets
            where normal is not null
        )
        select
            year,
            factor,
            level_key                  as level_sort,
            substr(level_key, 3)       as level,
            sum(stops)                 as stops,
            sum(delayed)               as delayed
        from factors
        group by all
    """,

    # Disruption cause x year
    "causes": """
        select
            year(service_date)                                  as year,
            coalesce(disruption_cause_group, 'unknown')         as cause_group,
            coalesce(disruption_cause, 'unknown')               as cause,
            count(distinct disruption_id)                       as disruptions,
            count(*)                                            as affected_stops,
            sum(delay_min) filter (where not is_cancelled)      as delay_minutes,
            count(*) filter (where is_cancelled)                as cancelled_stops
        from marts.fct_train_stops
        where is_during_disruption and is_rail_service
        group by all
    """,

    # Hour-to-hour delay propagation counts per year
    "propagation": """
        with route_hours as (
            select route_id, service_date, planned_hour_local as hour,
                   avg((delay_min >= 3)::int) as late_share
            from marts.fct_train_stops
            where is_rail_service and not is_cancelled and route_id is not null
            group by all
            having count(*) >= 5
        ),
        pairs as (
            select
                year(service_date)                   as year,
                late_share >= 0.2                    as late_now,
                lead(late_share) over w >= 0.2       as late_next,
                lead(hour) over w                    as next_hour,
                hour
            from route_hours
            window w as (partition by route_id, service_date order by hour)
        )
        select
            year,
            late_now,
            count(*)                                 as pairs,
            count(*) filter (where late_next)        as next_late
        from pairs
        where next_hour = hour + 1
        group by all
    """,
}


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH), read_only=True)

    for name, sql in EXTRACTS.items():
        path = OUT_DIR / f"{name}.parquet"
        # Sorted, so an unchanged dataset produces byte-identical files
        con.execute(f"COPY (SELECT * FROM ({sql}) ORDER BY ALL) TO '{path}' (FORMAT parquet, COMPRESSION zstd)")
        rows = con.execute(f"SELECT COUNT(*) FROM '{path}'").fetchone()[0]
        log.info("%s: %s rows, %.0f KB", path.relative_to(PROJECT_DIR),
                 f"{rows:,}", path.stat().st_size / 1024)

    con.close()


if __name__ == "__main__":
    main()
