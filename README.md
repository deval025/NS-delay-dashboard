# NS Delay Dashboard

An analytics warehouse that answers **when, where and why Dutch trains are unreliable**. It joins Rijden de Treinen per-stop service and disruption data with KNMI hourly weather and Dutch holidays, using DuckDB and dbt.

**Live dashboard:** [ns-delay.streamlit.app](https://ns-delay.streamlit.app/) · **dbt docs and lineage:** [deval025.github.io/NS-delay-dashboard/dbt](https://deval025.github.io/NS-delay-dashboard/dbt/)

The warehouse has 118 dbt tests, and every run re-derives the weather and disruption joins independently ([`analysis/verify/`](analysis/verify/)). The findings are [below](#findings-20232025-65m-train-stops).

## Data
| Source | What | Script |
|---|---|---|
| [Rijden de Treinen](https://www.rijdendetreinen.nl/en/open-data) | Per-stop services (2023 onwards, ~65M rows), disruptions (2011 onwards), stations | `src/Ingestion scripts/data_downloader.sh` |
| [KNMI Data Platform](https://dataplatform.knmi.nl/) | Hourly station observations (NetCDF), 2011 onwards | `src/Ingestion scripts/download_knmi.py` |
| `holidays` package, [Rijksoverheid](https://opendata.rijksoverheid.nl/) | Public holidays; school holidays per region (2019 onwards) | `src/Ingestion scripts/build_calendar_seeds.py` → `dbt/seeds/` (committed) |

Raw files go to `data/` and are never modified. Neither the data nor the database is committed.

## Pipeline and lineage
```mermaid
flowchart LR
    subgraph sources[Sources]
        rdt[Rijden de Treinen<br/>services, disruptions, stations]
        knmi[KNMI hourly<br/>NetCDF]
        hol[Holidays<br/>holidays pkg + Rijksoverheid]
    end
    subgraph duckdb[DuckDB raw]
        ns_raw[ns_services<br/>ns_disruptions<br/>ns_stations]
        knmi_raw[knmi_weather]
        knmi_clean[knmi_weather_clean<br/>knmi_stations]
    end
    subgraph dbt[dbt]
        stg[staging<br/>stg_ns__* · stg_knmi__*]
        int[intermediate<br/>station→KNMI mapping · hourly weather<br/>calendar · stops enriched]
        marts[marts<br/>fct_train_stops · bridge_stop_disruption<br/>dim_station · dim_route · dim_date]
    end
    rdt -- load_ns.py --> ns_raw
    knmi -- knmi_extract.py --> knmi_raw -- clean_knmi.py --> knmi_clean
    hol -- build_calendar_seeds.py --> seeds[dbt seeds]
    ns_raw --> stg
    knmi_clean --> stg
    seeds --> int
    stg --> int --> marts
    marts -- analysis/queries --> charts[README charts]
    marts -- build_extract.py --> parquet[Parquet extract] --> app[Streamlit dashboard]
```

The model-level lineage, with every column and test, is in the [dbt docs](https://deval025.github.io/NS-delay-dashboard/dbt/) (click the graph icon at the bottom right).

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
Across all operators, punctuality rose only from 84.7% (2023) to 85.6% (2025). NS's own trains are flat at about 84%; regional operators such as Arriva and R-net reach 88–91%. The weakest stations are on the Limburg and Brabant lines (Eygelshoven Markt 58%, Landgraaf, Venlo, Breda) and in the IJssel valley (Wijhe, Olst). The weakest domestic routes run through Brabant (Breda – Amersfoort, Dordrecht – Venlo, about 68–69%). International routes are worse still, often below 55%.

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

It's deployed on Streamlit Community Cloud from `main`, with the main file `dashboard/app.py`, and installs only `dashboard/requirements.txt`. Pushing an updated extract to `main` refreshes the live app.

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
3. Run the whole pipeline: download, load, clean, `dbt build`, independent verification, dbt docs, dashboard extract and charts.
   ```bash
   bash src/run_pipeline.sh
   ```

The services files are about 370 MB each; set `SERVICES_START_YEAR` to change how many years are downloaded (default 2023). Every step is idempotent, so re-running is safe. To keep the data somewhere other than `data/`, set `NS_DATA_DIR`.

The individual steps are listed in [`src/run_pipeline.sh`](src/run_pipeline.sh) if you want to run one on its own (for example `cd dbt && uv run dbt build --profiles-dir .`).

**Yearly refresh.** Rijden de Treinen publishes each year's files in early January. The pipeline runs from cron on 15 January:
```
0 12 15 1 * /bin/bash "/path/to/NS-delay-dashboard/src/run_pipeline.sh" >> "/path/to/NS-delay-dashboard/data/pipeline.log" 2>&1
```
It updates committed files (holiday seeds, dbt docs, dashboard extract, charts) but never commits them. Review them and push to update the live app and docs.
