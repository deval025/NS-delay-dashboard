"""Build the dbt seed files for the Dutch holiday calendar.

Writes (committed to the repo, so `dbt build` works without running this):
  dbt/seeds/public_holidays.csv   one row per public holiday, 2011-2030
  dbt/seeds/school_holidays.csv   one row per school holiday per region, 2019-2030

Sources:
  - Public holidays: the `holidays` Python package (country "NL").
  - School holidays: the official Rijksoverheid open-data API. The live API only
    lists the current school year onwards, so school years already in the seed
    file are kept, and the live API adds (or updates) newer ones.
    The very first run, when there is no seed file yet, also reads an archived
    copy of the same API response (Wayback Machine, October 2023) to get
    2019-2020 onwards. Earlier years are not available anywhere, so school
    holidays before 2019 are unknown.

Re-run once a year to pick up newly published school years.
"""

import csv
import logging
import os
import time
from datetime import date
from pathlib import Path

import holidays
import requests

# Logging: timestamp, level and script name on every line (set LOG_LEVEL=DEBUG for more detail)
logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("build_calendar_seeds")


PROJECT_DIR = Path(__file__).resolve().parents[2]
SEED_DIR = PROJECT_DIR / "dbt" / "seeds"

API_URL = "https://opendata.rijksoverheid.nl/v1/infotypes/schoolholidays?output=json"
ARCHIVED_API_URL = f"https://web.archive.org/web/20231001id_/{API_URL}"

FIRST_YEAR, LAST_YEAR = 2011, 2030


def api_date(timestamp):
    """Return the calendar date an API timestamp stands for.

    The API's times are not real instants: the same Saturday start appears as
    "2024-10-26T00:00Z" in one year and "2023-10-14T22:00Z" in another.
    Converting to local time would shift some dates by a day, so only the
    date part is used (checked against the official published dates).
    """
    return date.fromisoformat(timestamp[:10])


def get_json(url, attempts=4):
    """GET a JSON document, backing off when rate-limited (HTTP 429)."""
    for attempt in range(attempts):
        response = requests.get(url, timeout=60)
        if response.status_code != 429:
            response.raise_for_status()
            return response.json()
        time.sleep(30 * (attempt + 1))
    response.raise_for_status()


def read_existing_school_years(path):
    """Return {school_year: [row, ...]} from an existing seed file."""
    years = {}
    if path.exists():
        with open(path, newline="") as file:
            for row in csv.DictReader(file):
                row["start_date"] = date.fromisoformat(row["start_date"])
                row["end_date"] = date.fromisoformat(row["end_date"])
                years.setdefault(row["school_year"], []).append(row)
    return years


def fetch_school_years(url):
    """Return {school_year: [row, ...]} from one API response."""

    years = {}
    for item in get_json(url):
        for content in item["content"]:
            school_year = content["schoolyear"].replace(" ", "").strip()
            rows = []
            for vacation in content["vacations"]:
                for region in vacation["regions"]:
                    # "heel Nederland" means the same dates for every region
                    names = (
                        ["noord", "midden", "zuid"]
                        if region["region"].strip() == "heel Nederland"
                        else [region["region"].strip()]
                    )
                    for name in names:
                        rows.append({
                            "school_year": school_year,
                            "holiday_name": vacation["type"].strip(),
                            "region": name,
                            "start_date": api_date(region["startdate"]),
                            "end_date": api_date(region["enddate"]),
                        })
            years[school_year] = rows
    return years


def write_csv(path, rows, columns):
    with open(path, "w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    log.info("Wrote %d rows to %s", len(rows), path.relative_to(PROJECT_DIR))


def main():
    SEED_DIR.mkdir(parents=True, exist_ok=True)

    # ---- Public holidays ----
    public = holidays.country_holidays("NL", years=range(FIRST_YEAR, LAST_YEAR + 1))
    public_rows = [
        {"holiday_date": day, "holiday_name": name}
        for day, name in sorted(public.items())
    ]
    write_csv(SEED_DIR / "public_holidays.csv", public_rows,
              ["holiday_date", "holiday_name"])

    # ---- School holidays: existing seed (or the archive on a first run),
    #      then the live API adds/overrides newer school years ----
    school_path = SEED_DIR / "school_holidays.csv"
    school_years = read_existing_school_years(school_path)
    if not school_years:
        log.info("No school-holiday seed yet; reading the archived API copy...")
        school_years = fetch_school_years(ARCHIVED_API_URL)
        # The archive can redirect to another snapshot; make sure it is the right one
        missing = {"2022-2023", "2023-2024"} - set(school_years)
        if missing:
            raise RuntimeError(f"Archived API copy lacks school years {missing}")
    school_years.update(fetch_school_years(API_URL))

    school_rows = sorted(
        (row for rows in school_years.values() for row in rows),
        key=lambda r: (r["start_date"], r["region"]),
    )
    write_csv(school_path, school_rows,
              ["school_year", "holiday_name", "region", "start_date", "end_date"])
    log.info("School years: %s", ", ".join(sorted(school_years)))


if __name__ == "__main__":
    main()
