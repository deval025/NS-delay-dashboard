"""Load the raw Rijden de Treinen files into DuckDB, unchanged.

Creates (or replaces) three raw tables in project.duckdb:
  ns_services     one row per train stop     (data/NS_services_data/*.csv.gz)
  ns_disruptions  one row per disruption     (data/NS_disruptions_data/*.csv)
  ns_stations     one row per station        (data/NS_stations_data/*.csv)

Every column is loaded as text (all_varchar) so the raw layer matches the files
exactly; type casting and renaming happen in the dbt staging models.
Re-running replaces the tables, so nothing is ever duplicated.
"""

import os
from pathlib import Path

import duckdb


PROJECT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("NS_DATA_DIR", PROJECT_DIR / "data"))
DB_PATH = DATA_DIR / "project.duckdb"

TABLES = {
    "ns_services": DATA_DIR / "NS_services_data" / "services-*.csv.gz",
    "ns_disruptions": DATA_DIR / "NS_disruptions_data" / "disruptions-*.csv",
    "ns_stations": DATA_DIR / "NS_stations_data" / "stations-*.csv",
}


def main():
    con = duckdb.connect(str(DB_PATH))

    for table, pattern in TABLES.items():
        if not list(pattern.parent.glob(pattern.name)):
            raise FileNotFoundError(
                f"No files match {pattern}. Run data_downloader.sh first."
            )

        print(f"Loading {table} from {pattern} ...")
        # Parameters can't be used in DDL, so escape quotes in the path
        path = str(pattern).replace("'", "''")
        con.execute(f"""
            CREATE OR REPLACE TABLE {table} AS
            SELECT *
            FROM read_csv(
                '{path}',
                header = true,
                all_varchar = true,
                filename = 'source_file'
            )
        """)

        rows, files = con.execute(
            f"SELECT COUNT(*), COUNT(DISTINCT source_file) FROM {table}"
        ).fetchone()
        print(f"  {rows:,} rows from {files} file(s)")

    con.close()
    print("Done.")


if __name__ == "__main__":
    main()
