import csv
import logging
import os
from datetime import datetime
from pathlib import Path

import requests

# Logging: timestamp, level and script name on every line (set LOG_LEVEL=DEBUG for more detail)
logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("download_knmi")

# Read the API key from your private configuration folder
key_file = Path.home() / ".config" / "knmi" / "api_key"
api_key = key_file.read_text().strip()

if not api_key:
    raise ValueError("The KNMI API key file is empty.")

log.info("KNMI API key loaded.")

BASE_URL = (
    "https://api.dataplatform.knmi.nl/edr/v1/collections/"
    "hourly-in-situ-meteorological-observations-validated"
)

headers = {
    "Authorization": api_key
}

response = requests.get(
    f"{BASE_URL}/locations",
    headers=headers
)

response.raise_for_status()

stations = response.json()["features"]

# Exclude stations outside European Netherlands
stations = [
    station for station in stations
    if station["geometry"]["coordinates"][0] > 0
]

log.info("Found %d stations in European Netherlands.", len(stations))

station_ids = [
    station["id"]
    for station in stations
]

log.debug("First station ID: %s", station_ids[0])

# Years to download
START_YEAR = 2011
CURRENT_YEAR = datetime.now().year

# KNMI variables
PARAMETERS = "T,RH,FH,FX,W1,W2,W3,W5,W6"

# Where to save the downloaded data
PROJECT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("NS_DATA_DIR", PROJECT_DIR / "data")) / "KNMI_data"

DATA_DIR.mkdir(parents=True, exist_ok=True)
LOG_FILE = DATA_DIR / "download_log.csv"
def log_result(year, station_id, status, details=""):

    file_exists = LOG_FILE.exists()

    with open(LOG_FILE, "a", newline="") as file:
        writer = csv.writer(file)

        if not file_exists:
            writer.writerow([
                "timestamp",
                "year",
                "station",
                "status",
                "details"
            ])

        writer.writerow([
            datetime.now().isoformat(timespec="seconds"),
            year,
            station_id,
            status,
            details
        ])
log.info("Download period: %d–%d", START_YEAR, CURRENT_YEAR - 1)
log.info("Output folder: %s", DATA_DIR)



for year in range(START_YEAR, CURRENT_YEAR):

    year_dir = DATA_DIR / str(year)
    year_dir.mkdir(parents=True, exist_ok=True)

    for station_id in station_ids:

        filename = year_dir / f"{station_id.split('-')[-1]}.nc"

        # Skip completed historical downloads
        if filename.exists() and year < CURRENT_YEAR - 1:
            continue

        url = f"{BASE_URL}/locations/{station_id}"

        params = {
            "f": "netCDF4",
            "datetime": (
                f"{year}-01-01T00:00:00Z/"
                f"{year + 1}-01-01T00:00:00Z"
            ),
            "parameter-name": PARAMETERS,
        }

                
        try:
            response = requests.get(
                url,
                headers=headers,
                params=params,
                timeout=120
            )

            response.raise_for_status()

            filename.write_bytes(response.content)

            log_result(year, station_id, "downloaded")

            log.debug("Saved %s", filename)

        except requests.HTTPError as error:

            if error.response is not None and error.response.status_code == 404:
                log_result(year, station_id, "no_data", "No data available")
                log.info("No data: %s, %d", station_id, year)

            else:
                log_result(year, station_id, "failed", str(error))
                log.error("Failed: %s, %d: %s", station_id, year, error)

        except requests.RequestException as error:

            log_result(year, station_id, "failed", str(error))
            log.error("Failed: %s, %d: %s", station_id, year, error)
