# NS Delay Dashboard

An analytics warehouse that answers **when, where and why Dutch trains are unreliable**. It joins Rijden de Treinen disruption data with KNMI hourly weather, using DuckDB and dbt.

**Status:** ingestion, raw loading, KNMI cleaning and the dbt staging models are done. The intermediate and mart layers, the analysis and the dashboard are in progress.

## Data
| Source | What | Script |
|---|---|---|
| [Rijden de Treinen](https://www.rijdendetreinen.nl/en/open-data) | Per-stop services (2023 onwards, ~65M rows), disruptions (2011 onwards), stations | `src/Ingestion scripts/data_downloader.sh` |
| [KNMI Data Platform](https://dataplatform.knmi.nl/) | Hourly station observations (NetCDF), 2011 onwards | `src/Ingestion scripts/download_knmi.py` |

Raw files go to `data/` and are never modified. Neither the data nor the database is committed.

## Pipeline
```
RdT CSVs ──► load_ns.py ──► ns_services, ns_disruptions, ns_stations ─┐
                                                                      ├─► dbt staging ─► intermediate ─► marts
NetCDF ──► knmi_extract.py ──► knmi_weather ──► clean_knmi.py ────────┘
                                   (raw)        knmi_weather_clean, knmi_stations
```

## Reproduce
Requires Python 3.12+, [uv](https://docs.astral.sh/uv/) and `wget`.

1. Install the dependencies:
   ```bash
   uv sync
   ```
2. Get a free API key from the KNMI Data Platform and save it:
   ```bash
   mkdir -p ~/.config/knmi && echo "<your-key>" > ~/.config/knmi/api_key
   ```
3. Download the raw data:
   ```bash
   bash "src/Ingestion scripts/data_downloader.sh"
   ```
   ```bash
   uv run "src/Ingestion scripts/download_knmi.py"
   ```
   The services files are about 370 MB each. Set `SERVICES_START_YEAR` to change how many years are downloaded (default 2023).
4. Load everything into DuckDB and clean the KNMI data:
   ```bash
   uv run "src/Cleaning scripts/load_ns.py"
   ```
   ```bash
   uv run "src/Cleaning scripts/knmi_extract.py"
   ```
   ```bash
   uv run "src/Cleaning scripts/clean_knmi.py"
   ```
5. Build and test the dbt models:
   ```bash
   cd dbt && uv run dbt build --profiles-dir .
   ```

Every step is idempotent, so you can safely re-run any of them.

To keep the data somewhere other than `data/`, set `NS_DATA_DIR` for the scripts and `NS_DUCKDB_PATH` for dbt. To refresh yearly, schedule steps 3–4 with cron.
