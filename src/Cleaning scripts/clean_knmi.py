"""Clean the raw KNMI hourly observations and build a station table.

Input  : table `knmi_weather` (written by knmi_extract.py) + the NetCDF files
Output : tables `knmi_weather_clean` and `knmi_stations` in project.duckdb

The raw table is never modified, so this script can be re-run at any time.

Cleaning rules (each one's effect is printed when the script runs):
  1. Drop exact duplicate (station, datetime) rows. Each yearly download
     includes 1 January 00:00 UTC of the following year, so that hour appears
     in two files with identical values.
  2. Drop rows where every measurement is NULL. These are timestamps from
     periods when a station was not reporting.
  3. Weather indicators (W1..W6) must be 0 or 1. Anything else becomes NULL,
     and the valid values are cast to BOOLEAN.
  4. Physically impossible values become NULL (see RANGES below).
  5. A wind gust (FX) lower than the mean wind speed (FH) is impossible, so
     the gust becomes NULL. The mean wind speed is kept.

Deliberately NOT changed:
  - Temperature jumps > 10 °C within an hour. They occur on summer afternoons
    when a thunderstorm front passes, so they are real.
  - Extreme hourly rainfall (up to ~80 mm). These match known cloudbursts,
    and the dataset is already validated by KNMI.

Timestamps: a KNMI hourly value describes the hour ENDING at the timestamp.
Disruption times are naive local times, so a local-time column is added
for joining.
"""

import logging
import os
from pathlib import Path

import duckdb
from netCDF4 import Dataset

# Logging: timestamp, level and script name on every line (set LOG_LEVEL=DEBUG for more detail)
logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("clean_knmi")


# ==================================================
# 1. Paths
# ==================================================

PROJECT_DIR = Path(__file__).resolve().parents[2]

# NS_DATA_DIR lets the script run from a git worktree or another checkout
DATA_DIR = Path(os.environ.get("NS_DATA_DIR", PROJECT_DIR / "data"))
KNMI_DIR = DATA_DIR / "KNMI_data"
DB_PATH = DATA_DIR / "project.duckdb"

# Plausible physical limits for the Netherlands (generous on purpose)
RANGES = {
    "T": (-35, 45),     # °C, NL records are about -27 and 40.7
    "RH": (0, 150),     # mm per hour
    "FH": (0, 50),      # m/s, hourly mean wind
    "FX": (0, 80),      # m/s, maximum gust
}
INDICATORS = {
    "W1": "is_fog",
    "W2": "is_rain",
    "W3": "is_snow",
    "W5": "is_thunder",
    "W6": "is_ice",
}


# ==================================================
# 2. Station coordinates from the NetCDF files
# ==================================================

def read_station_coordinates():
    """Return one (station_id, lat, lon) row per station.

    Files are read newest year first. If a station was moved, the most
    recent position is kept.
    """
    coordinates = {}

    for file in sorted(KNMI_DIR.rglob("*.nc"), reverse=True):
        station = file.stem
        if station in coordinates:
            continue

        with Dataset(file, "r") as dataset:
            coordinates[station] = (
                float(dataset.variables["lat"][0]),
                float(dataset.variables["lon"][0]),
            )

    return [(s, lat, lon) for s, (lat, lon) in sorted(coordinates.items())]


# ==================================================
# 3. Build the cleaned weather table
# ==================================================

def range_check(column):
    low, high = RANGES[column]
    return f"CASE WHEN {column} BETWEEN {low} AND {high} THEN {column} END"


CLEAN_SQL = f"""
CREATE OR REPLACE TABLE knmi_weather_clean AS

WITH deduplicated AS (
    -- Rule 1: duplicates have identical values, so DISTINCT is enough
    SELECT DISTINCT *
    FROM knmi_weather
),

with_values AS (
    -- Rule 2: drop timestamps where nothing was measured
    SELECT *
    FROM deduplicated
    WHERE COALESCE(T, RH, FH, FX, W1, W2, W3, W5, W6) IS NOT NULL
),

range_checked AS (
    -- Rule 4: physically impossible values become NULL
    SELECT
        station,
        datetime,
        {range_check("T")}  AS T,
        {range_check("RH")} AS RH,
        {range_check("FH")} AS FH,
        {range_check("FX")} AS FX,
        W1, W2, W3, W5, W6
    FROM with_values
)

SELECT
    station                                         AS station_id,
    datetime                                        AS observed_at,
    timezone('Europe/Amsterdam', datetime)          AS observed_at_local,
    T                                               AS temperature_c,
    RH                                              AS precipitation_mm,
    FH                                              AS wind_speed_ms,
    -- Rule 5: a gust can't be lower than the mean wind
    CASE WHEN FX >= FH OR FH IS NULL THEN FX END    AS wind_gust_ms,
    -- Rule 3: indicators must be 0/1
    {",\n    ".join(
        f"CASE WHEN {code} IN (0, 1) THEN {code} = 1 END AS {name}"
        for code, name in INDICATORS.items()
    )}
FROM range_checked
ORDER BY station_id, observed_at
"""


STATIONS_SQL = """
CREATE OR REPLACE TABLE knmi_stations AS
SELECT
    c.station_id,
    c.latitude,
    c.longitude,
    MIN(w.observed_at)                    AS first_observation,
    MAX(w.observed_at)                    AS last_observation,
    COUNT(w.observed_at)                  AS observations,
    -- Which variables a station measures (many measure only wind or rain)
    COUNT(w.temperature_c)    > 0         AS has_temperature,
    COUNT(w.precipitation_mm) > 0         AS has_precipitation,
    COUNT(w.wind_speed_ms)    > 0         AS has_wind,
    COUNT(w.is_rain)          > 0         AS has_weather_codes
FROM station_coordinates AS c
LEFT JOIN knmi_weather_clean AS w USING (station_id)
GROUP BY ALL
ORDER BY station_id
"""


# ==================================================
# 4. Run
# ==================================================

def count(con, sql):
    return con.execute(sql).fetchone()[0]


def main():
    log.info("Database: %s", DB_PATH)
    con = duckdb.connect(str(DB_PATH))

    raw_rows = count(con, "SELECT COUNT(*) FROM knmi_weather")
    distinct_rows = count(
        con, "SELECT COUNT(*) FROM (SELECT DISTINCT * FROM knmi_weather)"
    )
    distinct_keys = count(
        con, "SELECT COUNT(DISTINCT (station, datetime)) FROM knmi_weather"
    )
    if distinct_rows != distinct_keys:
        raise RuntimeError(
            "Some duplicate (station, datetime) rows have different values; "
            "rule 1 assumes they are identical. Inspect them before cleaning."
        )

    log.info("Building knmi_weather_clean...")
    con.execute(CLEAN_SQL)

    log.info("Reading station coordinates from NetCDF files...")
    coordinates = read_station_coordinates()
    con.execute("""
        CREATE OR REPLACE TEMP TABLE station_coordinates (
            station_id VARCHAR, latitude DOUBLE, longitude DOUBLE
        )
    """)
    con.executemany(
        "INSERT INTO station_coordinates VALUES (?, ?, ?)", coordinates
    )
    con.execute(STATIONS_SQL)

    # ---- Report what each rule did ----
    clean_rows = count(con, "SELECT COUNT(*) FROM knmi_weather_clean")
    report = [
        "Cleaning report",
        f"  raw rows                      : {raw_rows:>12,}",
        f"  - exact duplicates removed    : {raw_rows - distinct_rows:>12,}",
        f"  - all-NULL rows removed       : {distinct_rows - clean_rows:>12,}",
        f"  = clean rows                  : {clean_rows:>12,}",
    ]

    nulled = con.execute("""
        SELECT
            COUNT(*) FILTER (WHERE r.W2 IS NOT NULL AND c.is_rain IS NULL),
            COUNT(*) FILTER (WHERE r.FX IS NOT NULL AND c.wind_gust_ms IS NULL),
            COUNT(*) FILTER (WHERE r.T  IS NOT NULL AND c.temperature_c IS NULL),
            COUNT(*) FILTER (WHERE r.RH IS NOT NULL AND c.precipitation_mm IS NULL),
            COUNT(*) FILTER (WHERE r.FH IS NOT NULL AND c.wind_speed_ms IS NULL)
        FROM knmi_weather_clean AS c
        JOIN (SELECT DISTINCT * FROM knmi_weather) AS r
          ON r.station = c.station_id AND r.datetime = c.observed_at
    """).fetchone()
    report += [
        "  values set to NULL:",
        f"    invalid rain indicator      : {nulled[0]:>12,}",
        f"    gust out of range / < mean  : {nulled[1]:>12,}",
        f"    temperature out of range    : {nulled[2]:>12,}",
        f"    precipitation out of range  : {nulled[3]:>12,}",
        f"    wind speed out of range     : {nulled[4]:>12,}",
    ]
    log.info("\n".join(report))

    log.info("Stations:\n%s", con.execute("""
        SELECT
            COUNT(*)                                AS stations,
            COUNT(*) FILTER (WHERE has_temperature)   AS with_temperature,
            COUNT(*) FILTER (WHERE has_precipitation) AS with_precipitation,
            COUNT(*) FILTER (WHERE has_wind)          AS with_wind,
            COUNT(*) FILTER (WHERE has_weather_codes) AS with_weather_codes
        FROM knmi_stations
    """).fetchdf().to_string(index=False))

    con.close()
    log.info("Done. Raw table knmi_weather was not modified.")


if __name__ == "__main__":
    main()
