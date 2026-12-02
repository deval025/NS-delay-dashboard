#!/bin/bash
# Download yearly Rijden de Treinen disruption CSVs (2011 to now).
# wget -N only re-downloads files that changed, so re-running is safe.

set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
OUT_DIR="${NS_DATA_DIR:-$PROJECT_DIR/data}/NS_disruptions_data"
mkdir -p "$OUT_DIR"

current_year=$(date +%Y)
for year in $(seq 2011 "$current_year"); do
    # The current year's file doesn't exist until January, so a 404 is expected
    wget -N -P "$OUT_DIR" \
        "https://opendata.rijdendetreinen.nl/public/disruptions/disruptions-$year.csv" \
        || echo "Not available yet: $year"
done
