# NS Delay Dashboard

An analytics warehouse that answers **when, where and why Dutch trains are unreliable**. It joins Rijden de Treinen per-stop service and disruption data with KNMI hourly weather and Dutch holidays, using DuckDB and dbt.

**Status:** the warehouse (110 dbt tests), the analysis and the Streamlit dashboard are done. The dashboard is ready to deploy to Streamlit Community Cloud.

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

## Findings (2023–2025, ~65M train stops)
"Punctual" follows NS's definition: the stop is not cancelled and is less than 3 minutes late. The queries are in [`analysis/queries/`](analysis/queries/) and the charts in [`docs/charts/`](docs/charts/).

**1. Where: the south-east is the least punctual, and the overall improvement is slight.**
Across all operators, punctuality rose only from 84.7% (2023) to 85.6% (2025). NS's own trains are flat at about 84%; regional operators such as Arriva and R-net reach 88–90%. The weakest stations are on the Limburg and Brabant lines (Eygelshoven Markt 58%, Landgraaf, Venlo, Breda) and in the IJssel valley (Wijhe, Olst). The weakest domestic routes run through Brabant (Breda – Amersfoort, Dordrecht – Venlo, about 68–69%). International routes are worse still, often below 55%.

![Least punctual stations](docs/charts/q1_worst_stations.png)
![Least punctual routes](docs/charts/q1_worst_routes.png)

**2. Weather: storms, heat and frost matter most; rain matters less.**
Compared with normal weather (13.5% of stops delayed), gusts of 20 m/s or more raise the delay rate 1.9×. Temperatures of 30 °C or more raise it 1.7×, hard frost 1.7×, snow 1.6× and moderate rain 1.4×. These are associations: weather also changes who travels and when.

![Weather effect](docs/charts/q2_weather_effect.png)

**3. Causes: broken-down trains cost the most delay minutes in total; track defects cost the most per incident.**
Broken-down trains account for 17% of all delay minutes at stops during disruptions. Defective track is rare (330 incidents) but costs about 920 minutes per incident, against 100 for a broken-down train.

![Disruption causes](docs/charts/q3_disruption_causes.png)

**4. Propagation: delays carry over.**
When a route is late in one hour (≥ 20% of its stops ≥ 3 min late), the next hour is late 51% of the time, against 12% otherwise: 4.4× as likely. Some of this is a shared cause (the same storm or disruption) rather than knock-on delays.

![Delay propagation](docs/charts/q4_delay_propagation.png)

**5. When: the rush hours on working days are worst.**
Punctuality falls to about 80% at 08:00 and 17:00–18:00 on working days. On school-holiday weekdays it's 3–7 points higher (the biggest gap is in the morning rush), and weekends are better still.

![Time patterns](docs/charts/q5_time_patterns.png)

## Dashboard
[`dashboard/app.py`](dashboard/app.py) is a Streamlit app with a year filter, headline numbers and one tab per question: trend, a station map with the least punctual stations and routes, weather, causes, knock-on delays and time of day. It reads a ~200 KB Parquet extract in `dashboard/data/` (committed), so it runs without the 65M-row database.

Run it locally:
```bash
uv run streamlit run dashboard/app.py
```

Deploy it on [Streamlit Community Cloud](https://share.streamlit.io): create an app from this repository with the main file `dashboard/app.py`. It installs only `dashboard/requirements.txt`.

After rebuilding the marts, refresh the extract:
```bash
uv run dashboard/build_extract.py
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
6. Run the analysis queries and redraw the charts:
   ```bash
   uv run analysis/make_charts.py
   ```

The holiday seeds are already committed. Re-run `uv run "src/Ingestion scripts/build_calendar_seeds.py"` once a year to add newly published school years.

Every step is idempotent, so you can safely re-run any of them.

To keep the data somewhere other than `data/`, set `NS_DATA_DIR` for the scripts and `NS_DUCKDB_PATH` for dbt. To refresh yearly, schedule steps 3–4 with cron.
