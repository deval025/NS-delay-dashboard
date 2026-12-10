#!/bin/bash
# Run the whole pipeline end to end: download -> load -> clean -> dbt -> verify
# -> docs -> dashboard extract -> charts. Every step is idempotent, so this is safe to
# re-run. Meant for a yearly cron job (new yearly files appear in January).
#
# It updates committed files (holiday seeds, dbt docs, dashboard extract,
# charts) but never commits or pushes: review the changes and push them
# yourself to update the live dashboard.
#
# Usage: bash src/run_pipeline.sh            (full run)
#        bash src/run_pipeline.sh docs       (only regenerate the dbt docs)

set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
export NS_DATA_DIR="${NS_DATA_DIR:-$PROJECT_DIR/data}"
export NS_DUCKDB_PATH="${NS_DUCKDB_PATH:-$NS_DATA_DIR/project.duckdb}"
export DBT_SEND_ANONYMOUS_USAGE_STATS=false

# cron has a minimal PATH, so find uv explicitly
UV="${UV:-$(command -v uv || echo "$HOME/.local/bin/uv")}"

cd "$PROJECT_DIR"
mkdir -p "$NS_DATA_DIR"

# Never run two pipelines at once (e.g. a manual run during the cron run)
exec 9>"$NS_DATA_DIR/.pipeline.lock"
flock -n 9 || { echo "Another pipeline run is in progress; exiting."; exit 1; }

step() { echo; echo "=== $(date '+%Y-%m-%d %H:%M:%S')  $*"; }

build_docs() {
    step "Generate dbt docs (single static page)"
    (cd dbt && "$UV" run dbt docs generate --profiles-dir . --static)
    mkdir -p docs/dbt
    # Replace this machine's absolute project path with a neutral placeholder
    sed "s#$PROJECT_DIR#<project>#g" dbt/target/static_index.html > docs/dbt/index.html
    echo "Wrote docs/dbt/index.html"
}

if [[ "${1:-}" == "docs" ]]; then
    build_docs
    exit 0
fi

step "Download Rijden de Treinen data"
bash "src/Ingestion scripts/data_downloader.sh"

step "Download KNMI data"
"$UV" run "src/Ingestion scripts/download_knmi.py"

step "Load raw NS files into DuckDB"
"$UV" run "src/Cleaning scripts/load_ns.py"

step "Load and clean KNMI data"
"$UV" run "src/Cleaning scripts/knmi_extract.py"
"$UV" run "src/Cleaning scripts/clean_knmi.py"

step "Refresh holiday calendar seeds"
"$UV" run "src/Ingestion scripts/build_calendar_seeds.py"

step "dbt build (models + tests)"
(cd dbt && "$UV" run dbt build --profiles-dir .)

step "Verify the joins independently (fails the run on any disagreement)"
"$UV" run analysis/verify/verify_joins.py

build_docs

step "Rebuild dashboard extract and charts"
"$UV" run dashboard/build_extract.py
"$UV" run analysis/make_charts.py

step "Done. Review 'git status' and push the updated files to refresh the live dashboard."
