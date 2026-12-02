#!/bin/bash
# Download Rijden de Treinen open data:
#   - yearly disruption CSVs (2011 to now)
#   - yearly per-stop service files (SERVICES_START_YEAR to now, ~370 MB each)
#   - the station list (with coordinates)
# wget -N only re-downloads files that changed, so re-running is safe.

set -euo pipefail

BASE_URL="https://opendata.rijdendetreinen.nl/public"
SERVICES_START_YEAR="${SERVICES_START_YEAR:-2023}"
STATIONS_FILE="stations-2023-09.csv"   # latest published station list

PROJECT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
DATA_DIR="${NS_DATA_DIR:-$PROJECT_DIR/data}"
mkdir -p "$DATA_DIR/NS_disruptions_data" "$DATA_DIR/NS_services_data" "$DATA_DIR/NS_stations_data"

current_year=$(date +%Y)

# A year's file is published in January of the following year,
# so a 404 for the current year is expected.
for year in $(seq 2011 "$current_year"); do
    wget -q -N -P "$DATA_DIR/NS_disruptions_data" "$BASE_URL/disruptions/disruptions-$year.csv" \
        || echo "Disruptions not available yet: $year"
done

for year in $(seq "$SERVICES_START_YEAR" "$current_year"); do
    wget -q -N -P "$DATA_DIR/NS_services_data" "$BASE_URL/services/services-$year.csv.gz" \
        || echo "Services not available yet: $year"
done

wget -q -N -P "$DATA_DIR/NS_stations_data" "$BASE_URL/stations/$STATIONS_FILE"

echo "Download complete: $DATA_DIR"
