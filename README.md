# NS Delay Dashboard

An analytics warehouse that answers **when, where and why Dutch trains are unreliable**. It joins Rijden de Treinen disruption data with KNMI hourly weather, using DuckDB and dbt.

**Status:** the warehouse is done: ingestion, staging, intermediate and marts, with 110 dbt tests. The analysis and the dashboard are in progress.

## Data
| Source | What | Script |
|---|---|---|
| [Rijden de Treinen](https://www.rijdendetreinen.nl/en/open-data) | Per-stop services (2023 onwards, ~65M rows), disruptions (2011 onwards), stations | `src/Ingestion scripts/data_downloader.sh` |
| [KNMI Data Platform](https://dataplatform.knmi.nl/) | Hourly station observations (NetCDF), 2011 onwards | `src/Ingestion scripts/download_knmi.py` |
| `holidays` package, [Rijksoverheid](https://opendata.rijksoverheid.nl/) | Public holidays; school holidays per region (2019 onwards) | `src/Ingestion scripts/build_calendar_seeds.py` → `dbt/seeds/` (committed) |

Raw files go to `data/` and are never modified. Neither the data nor the database is committed.

## Pipeline
```
RdT CSVs ──► load_ns.py ──► ns_services, ns_disruptions, ns_stations ─┐
                                                                      ├─► dbt staging ─► intermediate ─► marts
NetCDF ──► knmi_extract.py ──► knmi_weather ──► clean_knmi.py ────────┤
                                   (raw)        knmi_weather_clean,   │
                                                knmi_stations         │
holiday seeds (dbt/seeds) ────────────────────────────────────────────┘
```

**Marts** (schema `marts`):

| Table | Grain |
|---|---|
| `fct_train_stops` | One row per train stop, 2023–2025 (~65M): delays, cancellations, punctuality (< 3 min, NS definition), weather in the scheduled hour, the active disruption |
| `bridge_stop_disruption` | Every (stop, disruption) pair. Overlapping disruptions are possible; the fact table shows the most recently started one. |
| `dim_station`, `dim_route`, `dim_date` | Stations with their KNMI stations, origin–destination routes, and the calendar with holidays |

Each Dutch railway station gets weather from the nearest KNMI station that measures that variable (about 14 km away on average). A stop is matched to the weather of the hour it was scheduled in.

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

The holiday seeds are already committed. Re-run `uv run "src/Ingestion scripts/build_calendar_seeds.py"` once a year to add newly published school years.

Every step is idempotent, so you can safely re-run any of them.

To keep the data somewhere other than `data/`, set `NS_DATA_DIR` for the scripts and `NS_DUCKDB_PATH` for dbt. To refresh yearly, schedule steps 3–4 with cron.
