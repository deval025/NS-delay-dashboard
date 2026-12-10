"""Load the raw Rijden de Treinen files into DuckDB, unchanged.

Creates (or replaces) three raw tables in project.duckdb:
  ns_services     one row per train stop     (data/NS_services_data/*.csv.gz)
  ns_disruptions  one row per disruption     (data/NS_disruptions_data/*.csv)
  ns_stations     one row per station        (data/NS_stations_data/*.csv)

Every column is loaded as text (all_varchar) so the raw layer matches the files
exactly; type casting and renaming happen in the dbt staging models.
Re-running replaces the tables, so nothing is ever duplicated.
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
log = logging.getLogger("load_ns")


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

        log.info("Loading %s from %s ...", table, pattern)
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
        log.info("  %s: %s rows from %d file(s)", table, f"{rows:,}", files)

    con.close()
    log.info("Done.")


if __name__ == "__main__":
    main()
