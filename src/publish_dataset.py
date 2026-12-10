"""Export the public dataset: Parquet files plus a dataset card.

Writes to data/publish/ (not in git):
  fct_train_stops_<year>.parquet   one row per train stop, one file per year
  bridge_stop_disruption.parquet   every (stop, disruption) overlap
  dim_station / dim_route / dim_date .parquet
  disruptions.parquet              every disruption since 2011
  station_weather_hourly.parquet   hourly weather at each Dutch station
  README.md                        dataset card (Hugging Face reads its YAML header)
  dataset-metadata.json            Kaggle metadata (only with --kaggle-id)

Upload afterwards with the Hugging Face and Kaggle CLIs (see README).

Usage: uv run src/publish_dataset.py [--kaggle-id user/slug]
"""

import argparse
import json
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
log = logging.getLogger("publish_dataset")

PROJECT_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.environ.get("NS_DATA_DIR", PROJECT_DIR / "data"))
DB_PATH = DATA_DIR / "project.duckdb"
OUT_DIR = DATA_DIR / "publish"
REPO_URL = "https://github.com/deval025/NS-delay-dashboard"

TITLE = "Dutch train punctuality with weather and disruptions"
KAGGLE_TITLE = "Dutch train punctuality, weather and disruptions"  # Kaggle allows 6-50 characters
SUBTITLE = "Every Dutch train stop 2023-2025 with its delay, hourly weather and disruptions"  # Kaggle allows 20-80 characters

# file name -> (SQL, one-line description). Sorted output, so unchanged data gives identical files.
TABLES = {
    "bridge_stop_disruption": (
        "select * from marts.bridge_stop_disruption order by all",
        "Every (stop, disruption) pair where a stop was scheduled at an affected station during the disruption. "
        "is_primary marks the one shown on fct_train_stops."),
    "dim_station": (
        "select * from marts.dim_station order by station_code",
        "One row per station code, with coordinates and the nearest KNMI weather station per variable."),
    "dim_route": (
        "select * from marts.dim_route order by route_id",
        "One row per origin–destination route, with its service count."),
    "dim_date": (
        "select * from marts.dim_date order by calendar_date",
        "One row per day 2011–2026: weekend, public holiday and school holiday flags."),
    "disruptions": (
        "select * from staging.stg_ns__disruptions order by disruption_id",
        "Every disruption NS communicated since 2011: cause, affected stations, start and end (local time)."),
    "station_weather_hourly": (
        """select station_code, observed_at, timezone('Europe/Amsterdam', observed_at) as observed_at_local,
                  temperature_c, precipitation_mm, wind_speed_ms, wind_gust_ms,
                  is_fog, is_rain, is_snow, is_thunder, is_ice
           from intermediate.int_ns_station__weather_hourly order by station_code, observed_at""",
        "Hourly weather at every Dutch railway station 2023–2025, from its nearest KNMI station per variable. "
        "Each value covers the hour ending at observed_at."),
}


def export(con):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    files = []

    years = [r[0] for r in con.sql(
        "select distinct year(service_date) from marts.fct_train_stops order by 1").fetchall()]
    for year in years:
        sql = f"select * from marts.fct_train_stops where year(service_date) = {year} order by stop_id"
        files.append(write(con, f"fct_train_stops_{year}", sql,
                           f"Train stops in {year}: one row per stop, with delay, punctuality, weather and disruption."))

    for name, (sql, description) in TABLES.items():
        files.append(write(con, name, sql, description))
    return years, files


def write(con, name, sql, description):
    path = OUT_DIR / f"{name}.parquet"
    con.execute(f"COPY ({sql}) TO '{path}' (FORMAT parquet, COMPRESSION zstd)")
    rows = con.execute(f"SELECT COUNT(*) FROM '{path}'").fetchone()[0]
    size_mb = path.stat().st_size / 1e6
    log.info("%-28s %12s rows %8.1f MB", path.name, f"{rows:,}", size_mb)
    return {"name": name, "file": path.name, "rows": rows, "size_mb": size_mb, "description": description}


def card_body(years, files):
    """The dataset description, shared by the Hugging Face card and Kaggle."""
    period = f"{years[0]}–{years[-1]}"
    total = sum(f["rows"] for f in files if f["name"].startswith("fct_"))
    table = "\n".join(f"| `{f['file']}` | {f['rows']:,} | {f['size_mb']:.1f} MB | {f['description']} |"
                      for f in files)
    return f"""# {TITLE} ({period})

Every train stop in the Netherlands in {period} ({total:,} stops), with its planned time, delay,
cancellation and punctuality, joined to the hourly weather at the station and to any disruption
active there. Built with DuckDB and dbt in [NS-delay-dashboard]({REPO_URL}), where the code, tests and
an independent verification of the joins live.

## Files
| File | Rows | Size | Contents |
|---|---:|---:|---|
{table}

## How the tables join
- `fct_train_stops.station_code` → `dim_station.station_code`
- `fct_train_stops.route_id` → `dim_route.route_id`
- `fct_train_stops.service_date` → `dim_date.calendar_date`
- `fct_train_stops.stop_id` → `bridge_stop_disruption.stop_id` → `disruptions.disruption_id`
- `fct_train_stops.station_code` + the hour ending after `planned_at` → `station_weather_hourly`

## Definitions
- **Delay** (`delay_min`): arrival delay in whole minutes, or departure delay at a service's first stop. Never negative.
- **Punctual** (`is_punctual`): not cancelled and less than 3 minutes late (NS's definition).
  Empty for the ~22k stops that have no planned time.
- **Operating day** (`service_date`): NS's operating day, not the calendar date. Stops after midnight
  keep the previous date, so the `dim_date` flags follow that day. `planned_at_local` is the real clock time.
- **Weather**: KNMI hourly values describe the hour *ending* at their timestamp. A stop at 14:23 uses the
  value stamped 15:00. Each station takes each variable from the nearest KNMI station that measured it
  for at least 90% of hours (about 14 km on average). Foreign stations have no weather.
- **Rail only**: `is_rail_service` is false for replacement buses, metros and trams.
- Timestamps ending in `_at` are UTC instants; columns ending in `_local` are Europe/Amsterdam wall-clock time.

## Known quirks
- `operator` maps 48 raw spellings to 21 operators; codes that couldn't be identified are `Unknown`.
  The original value is in `operator_raw`.
- About 54k stops (0.08%) use station codes missing from the official station list (metro stops,
  some foreign stations); `dim_station` includes them without coordinates.
- 14,702 disruptions (almost all before 2023) have no station list, so they can't be matched to stops.
- Weather and delay are associated, not proven cause and effect: weather moves with season, time of day
  and NS's own timetable changes.

## License and attribution
Licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Derived from, and crediting:
- train services and disruptions: [Rijden de Treinen](https://www.rijdendetreinen.nl/en/open-data), CC BY 4.0
- stations: [Rijden de Treinen](https://www.rijdendetreinen.nl/en/open-data/stations), CC0
- hourly weather: [KNMI](https://dataplatform.knmi.nl/dataset/hourly-in-situ-meteorological-observations-validated-1-0), CC BY 4.0
- school holidays: [Rijksoverheid](https://opendata.rijksoverheid.nl/); public holidays: the `holidays` package

The data was cleaned, joined and aggregated by this project ({REPO_URL}). The code is MIT-licensed.
"""


def write_hf_card(years, files, body):
    """README.md with the YAML header Hugging Face uses for license, tags and the data viewer."""
    configs = [f"- config_name: fct_train_stops\n  data_files: \"fct_train_stops_*.parquet\"\n  default: true"]
    configs += [f"- config_name: {f['name']}\n  data_files: \"{f['file']}\""
                for f in files if not f["name"].startswith("fct_")]
    header = "\n".join([
        "---",
        "license: cc-by-4.0",
        f"pretty_name: \"{TITLE} ({years[0]}–{years[-1]})\"",
        "language: [en]",
        "tags: [transportation, railways, netherlands, weather, punctuality, duckdb, dbt]",
        "size_categories: [10M<n<100M]",
        "configs:",
        *configs,
        "---",
        "",
    ])
    (OUT_DIR / "README.md").write_text(header + body)
    log.info("Wrote %s", (OUT_DIR / "README.md").relative_to(DATA_DIR))


def write_kaggle_metadata(kaggle_id, years, files, body):
    meta = {
        "id": kaggle_id,
        "title": KAGGLE_TITLE,
        "subtitle": SUBTITLE,
        "description": body,
        "licenses": [{"name": "CC-BY-4.0"}],
        "keywords": ["transportation", "weather", "europe", "tabular"],
        "resources": [{"path": f["file"], "description": f["description"]} for f in files],
    }
    path = OUT_DIR / "dataset-metadata.json"
    path.write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    log.info("Wrote %s for Kaggle dataset %s", path.relative_to(DATA_DIR), kaggle_id)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--kaggle-id", help="Kaggle dataset id, e.g. username/ns-train-delays")
    args = parser.parse_args()

    con = duckdb.connect(str(DB_PATH), read_only=True)
    years, files = export(con)
    con.close()

    body = card_body(years, files)
    write_hf_card(years, files, body)
    if args.kaggle_id:
        write_kaggle_metadata(args.kaggle_id, years, files, body)
    log.info("Dataset ready in %s (%.0f MB)", OUT_DIR, sum(f["size_mb"] for f in files))


if __name__ == "__main__":
    main()
