# NS Delay Dashboard

An analytics warehouse that answers **when, where and why Dutch trains are unreliable**. It joins Rijden de Treinen disruption data with KNMI hourly weather, using DuckDB and dbt.

**Status:** ingestion, KNMI cleaning and KNMI staging models are done. Disruption models, marts, the analysis and the dashboard are in progress.

## Data
| Source | What | Script |
|---|---|---|
| [Rijden de Treinen](https://www.rijdendetreinen.nl/en/open-data) | Yearly disruption CSVs, 2011 onwards | `src/Ingestion scripts/data_downloader.sh` |
| [KNMI Data Platform](https://dataplatform.knmi.nl/) | Hourly station observations (NetCDF), 2011 onwards | `src/Ingestion scripts/download_knmi.py` |

Raw files go to `data/` and are never modified. Neither the data nor the database is committed.

## Pipeline
```
raw CSV / NetCDF ──► knmi_extract.py ──► knmi_weather (DuckDB, raw)
                                              │
                                   clean_knmi.py
                                              ▼
                      knmi_weather_clean, knmi_stations
                                              │
                                     dbt (staging → marts)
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
4. Load the KNMI data into DuckDB and clean it:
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
