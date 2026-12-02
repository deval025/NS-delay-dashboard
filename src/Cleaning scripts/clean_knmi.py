from pathlib import Path
import duckdb


# ==================================================
# 1. Paths and database connection
# ==================================================

PROJECT_DIR = Path(__file__).resolve().parents[2]
DB_PATH = PROJECT_DIR / "data" / "project.duckdb"

VARIABLES = ["T", "RH", "FH", "FX", "W1", "W2", "W3", "W5", "W6"]
INDICATORS = ["W1", "W2", "W3", "W5", "W6"]
MEASUREMENTS = ["T", "RH", "FH", "FX"]

con = duckdb.connect(str(DB_PATH), read_only=True)


# ==================================================
# 2. Helper function for displaying query results
# ==================================================

def print_query(title, query):
    """Run a SQL query and print its column names and results."""

    print("\n" + "=" * 70)
    print(title)
    print("=" * 70)

    result = con.execute(query)

    columns = [description[0] for description in result.description]
    rows = result.fetchall()

    if not rows:
        print("No results.")
        return

    # Print a simple table without requiring Pandas
    widths = []

    for i, column in enumerate(columns):
        width = max(
            len(str(column)),
            max(len(str(row[i])) for row in rows)
        )
        widths.append(min(width, 35))

    header = " | ".join(
        str(column).ljust(widths[i])
        for i, column in enumerate(columns)
    )

    print(header)
    print("-" * len(header))

    for row in rows:
        print(" | ".join(
            str(value).ljust(widths[i])
            for i, value in enumerate(row)
        ))


# ==================================================
# 3. Check whether the table exists
# ==================================================

table_exists = con.execute("""
    SELECT COUNT(*)
    FROM information_schema.tables
    WHERE table_name = 'knmi_weather'
""").fetchone()[0]

if not table_exists:
    con.close()
    raise RuntimeError(
        "Table 'knmi_weather' does not exist in the database."
    )

print("Found table: knmi_weather")


# ==================================================
# 4. General dataset overview
# ==================================================

print_query(
    "1. GENERAL DATASET OVERVIEW",
    """
    SELECT
        COUNT(*) AS total_rows,
        COUNT(DISTINCT station) AS stations,
        COUNT(DISTINCT (station, datetime)) AS unique_observations,
        MIN(datetime) AS first_timestamp,
        MAX(datetime) AS last_timestamp
    FROM knmi_weather
    """
)


# ==================================================
# 5. Check table column types
# ==================================================

print_query(
    "2. TABLE STRUCTURE AND DATA TYPES",
    """
    SELECT
        column_name,
        data_type
    FROM information_schema.columns
    WHERE table_name = 'knmi_weather'
    ORDER BY ordinal_position
    """
)


# ==================================================
# 6. Check missing values per variable
# ==================================================

missing_columns = ",\n".join(
    f"COUNT(*) FILTER (WHERE {variable} IS NULL) AS {variable}_missing"
    for variable in VARIABLES
)

print_query(
    "3. MISSING VALUES PER VARIABLE",
    f"""
    SELECT
        COUNT(*) AS total_rows,
        {missing_columns}
    FROM knmi_weather
    """
)


# ==================================================
# 7. Check variable availability per station
# ==================================================

print("\n" + "=" * 70)
print("4. VARIABLE AVAILABILITY PER STATION")
print("=" * 70)

for variable in VARIABLES:

    query = f"""
        SELECT
            COUNT(*) AS total_stations,
            COUNT(*) FILTER (
                WHERE observations > 0
            ) AS stations_with_data,
            COUNT(*) FILTER (
                WHERE observations = 0
            ) AS stations_without_data
        FROM (
            SELECT
                station,
                COUNT({variable}) AS observations
            FROM knmi_weather
            GROUP BY station
        ) AS station_data
    """

    result = con.execute(query).fetchone()

    print(
        f"{variable:>3}: "
        f"{result[1]} stations with data, "
        f"{result[2]} stations without data"
    )


# ==================================================
# 8. Missing values per station
# ==================================================

print("\n" + "=" * 70)
print("5. MISSING VALUES PER STATION")
print("=" * 70)

for variable in VARIABLES:

    print(f"\nVariable: {variable}")

    query = f"""
        SELECT
            station,
            COUNT(*) AS total_observations,
            COUNT(*) FILTER (
                WHERE {variable} IS NULL
            ) AS missing_observations
        FROM knmi_weather
        GROUP BY station
        HAVING COUNT(*) FILTER (
            WHERE {variable} IS NULL
        ) > 0
        ORDER BY missing_observations DESC
        LIMIT 10
    """

    rows = con.execute(query).fetchall()

    if not rows:
        print("No missing values.")
        continue

    print("Station | Total observations | Missing observations")

    for row in rows:
        print(f"{row[0]} | {row[1]:,} | {row[2]:,}")


# ==================================================
# 9. Check duplicate station/timestamp combinations
# ==================================================

print_query(
    "6. DUPLICATE OBSERVATIONS",
    """
    SELECT
        COUNT(*) AS total_rows,
        COUNT(DISTINCT (station, datetime)) AS unique_observations,
        COUNT(*) - COUNT(
            DISTINCT (station, datetime)
        ) AS duplicate_observations
    FROM knmi_weather
    """
)


# Show examples of duplicate observations

print_query(
    "7. EXAMPLES OF DUPLICATE OBSERVATIONS",
    """
    SELECT
        station,
        datetime,
        COUNT(*) AS occurrences
    FROM knmi_weather
    GROUP BY station, datetime
    HAVING COUNT(*) > 1
    ORDER BY datetime, station
    LIMIT 20
    """
)


# ==================================================
# 10. Check timestamp intervals
# ==================================================

print_query(
    "8. TIMESTAMP INTERVAL CHECK",
    """
    WITH intervals AS (
        SELECT
            station,
            datetime,
            LAG(datetime) OVER (
                PARTITION BY station
                ORDER BY datetime
            ) AS previous_datetime
        FROM knmi_weather
    ),

    differences AS (
        SELECT
            station,
            DATE_DIFF(
                'second',
                previous_datetime,
                datetime
            ) AS interval_seconds
        FROM intervals
        WHERE previous_datetime IS NOT NULL
    )

    SELECT
        COUNT(*) AS total_intervals,

        COUNT(*) FILTER (
            WHERE interval_seconds = 3600
        ) AS hourly_intervals,

        COUNT(*) FILTER (
            WHERE interval_seconds < 3600
        ) AS intervals_shorter_than_one_hour,

        COUNT(*) FILTER (
            WHERE interval_seconds > 3600
        ) AS intervals_longer_than_one_hour

    FROM differences
    """
)


# Show stations with irregular intervals

print_query(
    "9. IRREGULAR INTERVALS PER STATION",
    """
    WITH intervals AS (
        SELECT
            station,
            datetime,
            LAG(datetime) OVER (
                PARTITION BY station
                ORDER BY datetime
            ) AS previous_datetime
        FROM knmi_weather
    )

    SELECT
        station,
        COUNT(*) FILTER (
            WHERE DATE_DIFF(
                'second',
                previous_datetime,
                datetime
            ) <> 3600
        ) AS irregular_intervals

    FROM intervals
    WHERE previous_datetime IS NOT NULL
    GROUP BY station
    HAVING COUNT(*) FILTER (
        WHERE DATE_DIFF(
            'second',
            previous_datetime,
            datetime
        ) <> 3600
    ) > 0
    ORDER BY irregular_intervals DESC
    """
)


# ==================================================
# 11. Check numeric measurement ranges
# ==================================================

print_query(
    "10. NUMERIC VARIABLE RANGES",
    """
    SELECT
        MIN(T) AS min_temperature,
        MAX(T) AS max_temperature,

        MIN(RH) AS min_precipitation,
        MAX(RH) AS max_precipitation,

        MIN(FH) AS min_wind_speed,
        MAX(FH) AS max_wind_speed,

        MIN(FX) AS min_wind_gust,
        MAX(FX) AS max_wind_gust

    FROM knmi_weather
    """
)


# ==================================================
# 12. Check wind consistency
# ==================================================

print_query(
    "11. WIND SPEED AND WIND GUST CONSISTENCY",
    """
    SELECT
        COUNT(*) AS comparable_observations,

        COUNT(*) FILTER (
            WHERE FX < FH
        ) AS gust_lower_than_mean_wind,

        COUNT(*) FILTER (
            WHERE FX >= FH
        ) AS valid_wind_relationship

    FROM knmi_weather
    WHERE FX IS NOT NULL
      AND FH IS NOT NULL
    """
)


# ==================================================
# 13. Check weather indicator values
# ==================================================

print("\n" + "=" * 70)
print("12. WEATHER INDICATOR VALUE DISTRIBUTIONS")
print("=" * 70)

for variable in INDICATORS:

    print(f"\nVariable: {variable}")

    query = f"""
        SELECT
            {variable} AS value,
            COUNT(*) AS occurrences
        FROM knmi_weather
        WHERE {variable} IS NOT NULL
        GROUP BY {variable}
        ORDER BY {variable}
    """

    rows = con.execute(query).fetchall()

    for row in rows:
        print(f"Value {row[0]}: {row[1]:,} observations")


# ==================================================
# 14. Check station coverage
# ==================================================

print_query(
    "13. OBSERVATION COVERAGE PER STATION",
    """
    SELECT
        station,
        COUNT(*) AS observations,
        COUNT(DISTINCT datetime) AS unique_timestamps,
        MIN(datetime) AS first_observation,
        MAX(datetime) AS last_observation
    FROM knmi_weather
    GROUP BY station
    ORDER BY station
    """
)


# ==================================================
# 15. Check NULL station and timestamp values
# ==================================================

print_query(
    "14. MISSING STATION OR TIMESTAMP",
    """
    SELECT
        COUNT(*) FILTER (
            WHERE station IS NULL
        ) AS missing_station,

        COUNT(*) FILTER (
            WHERE datetime IS NULL
        ) AS missing_datetime

    FROM knmi_weather
    """
)


# ==================================================
# 16. Close database connection
# ==================================================

con.close()

print("\n" + "=" * 70)
print("KNMI DATA QUALITY CHECKS COMPLETED")
print("=" * 70)
print("No data has been changed or deleted.")
