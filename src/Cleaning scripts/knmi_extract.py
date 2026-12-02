import os
from pathlib import Path

import pandas as pd
import numpy as np
import duckdb

from netCDF4 import Dataset, num2date


# --------------------------------------------------
# 1. Define project paths
# --------------------------------------------------

PROJECT_DIR = Path(__file__).resolve().parents[2]

BASE_DATA_DIR = Path(os.environ.get("NS_DATA_DIR", PROJECT_DIR / "data"))
DATA_DIR = BASE_DATA_DIR / "KNMI_data"
DB_PATH = BASE_DATA_DIR / "project.duckdb"


# --------------------------------------------------
# 2. Find all NetCDF files
# --------------------------------------------------

files = sorted(DATA_DIR.rglob("*.nc"))

print(f"NetCDF files found: {len(files)}")

if not files:
    raise FileNotFoundError(f"No NetCDF files found in {DATA_DIR}")


# --------------------------------------------------
# 3. Define weather variables
# --------------------------------------------------

variables = [
    "T",
    "RH",
    "FH",
    "FX",
    "W1",
    "W2",
    "W3",
    "W5",
    "W6"
]


# --------------------------------------------------
# 4. Extract data from every NetCDF file
# --------------------------------------------------

dataframes = []

for i, file in enumerate(files, start=1):

    station = file.stem
    year = file.parent.name

    # Print progress every 50 files
    if i % 50 == 0 or i == 1 or i == len(files):
        print(
            f"Processing file {i}/{len(files)}: "
            f"{year}, station {station}"
        )

    with Dataset(file, "r") as dataset:

        # Read timestamps
        time_variable = dataset.variables["time"]

        timestamps = num2date(
            time_variable[:],
            units=time_variable.units,
            calendar=time_variable.calendar,
            only_use_cftime_datetimes=False,
            only_use_python_datetimes=True
        )

        timestamps = pd.to_datetime(timestamps, utc=True)

        # Extract weather variables
        data = {}

        for variable in variables:

            if variable in dataset.variables:

                values = dataset.variables[variable][0, :]

                # Convert masked values to NaN
                values = (
                    np.ma.asarray(values)
                    .astype(float)
                    .filled(np.nan)
                )

            else:

                # Variable not available at this station
                values = np.full(len(timestamps), np.nan)

            data[variable] = values

        # Create DataFrame for this station and year
        df = pd.DataFrame(data)

        df.insert(0, "datetime", timestamps)
        df.insert(1, "station", station)

        dataframes.append(df)


# --------------------------------------------------
# 5. Combine all DataFrames
# --------------------------------------------------

print("\nCombining extracted data...")

combined_df = pd.concat(
    dataframes,
    ignore_index=True
)

print("\nExtraction completed.")
print(f"Total observations: {len(combined_df):,}")
print(f"Number of columns: {len(combined_df.columns)}")

print("\nMissing values per variable:")

print(
    combined_df[variables]
    .isna()
    .sum()
)


# --------------------------------------------------
# 6. Connect to DuckDB
# --------------------------------------------------

print("\nConnecting to DuckDB...")

con = duckdb.connect(str(DB_PATH))


# --------------------------------------------------
# 7. Register DataFrame in DuckDB
# --------------------------------------------------

con.register("weather_df", combined_df)


# --------------------------------------------------
# 8. Store everything in one table
# --------------------------------------------------

print("\nWriting data to DuckDB...")

con.execute("""
    CREATE OR REPLACE TABLE knmi_weather AS
    SELECT *
    FROM weather_df
""")


# --------------------------------------------------
# 9. Verify the stored table
# --------------------------------------------------

result = con.execute("""
    SELECT
        COUNT(*) AS total_rows,
        COUNT(DISTINCT station) AS stations,
        MIN(datetime) AS first_timestamp,
        MAX(datetime) AS last_timestamp
    FROM knmi_weather
""").fetchdf()

print("\nDuckDB validation:")
print(result)


# --------------------------------------------------
# 10. Close connection
# --------------------------------------------------

con.close()

print("\nFinished. Data stored in project.duckdb.")
