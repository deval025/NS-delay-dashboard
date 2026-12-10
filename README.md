# NS Delay Dashboard

An analytics warehouse for exploring **when, where and why Dutch trains are unreliable**. It combines every train stop from Rijden de Treinen (~65M stops, 2023–2025) with disruptions, KNMI hourly weather and Dutch holidays, using DuckDB and dbt.

**Live dashboard:** [ns-delay.streamlit.app](https://ns-delay.streamlit.app/) · **dbt docs and lineage:** [deval025.github.io/NS-delay-dashboard/dbt](https://deval025.github.io/NS-delay-dashboard/dbt/) · **Dataset:** [Hugging Face](https://huggingface.co/datasets/Deval025/ns-train-delays) / [Kaggle](https://www.kaggle.com/datasets/devalpatel01/ns-train-delays)

The processed data (every stop with its delay, weather and disruption, as Parquet) is published under CC BY 4.0, so you can explore the questions below without running the pipeline. With DuckDB:
```sql
select * from 'hf://datasets/Deval025/ns-train-delays/fct_train_stops_2025.parquet' limit 10;
```

## Questions you can explore
- Which stations and routes are least punctual, and is that improving year over year?
- How does the delay rate differ in rain, wind, heat, frost and snow?
- Which disruption causes cost the most delay minutes?
- Do delays carry over: does a late hour on a route predict a late next hour?
- When are trains least reliable: time of day, weekends, school holidays?

Each question has a SQL query in [`analysis/queries/`](analysis/queries/) and a tab in the dashboard. `uv run analysis/make_charts.py` draws a chart per question into `docs/charts/`. "Punctual" follows NS's definition: not cancelled and less than 3 minutes late.

These comparisons show association, not cause: weather moves together with season, time of day and NS's own timetable changes.

## Data
| Source | What |
|---|---|
| [Rijden de Treinen](https://www.rijdendetreinen.nl/en/open-data) | Every train stop with its delay (2023 onwards), disruptions (2011 onwards), stations |
| [KNMI Data Platform](https://dataplatform.knmi.nl/) | Hourly weather per station: temperature, rain, wind, fog, snow, thunder, ice |
| `holidays` package, [Rijksoverheid](https://opendata.rijksoverheid.nl/) | Public holidays; school holidays per region (2019 onwards), committed as dbt seeds |

## How it works
```mermaid
flowchart LR
    subgraph sources[Sources]
        rdt[Rijden de Treinen<br/>stops, disruptions, stations]
        knmi[KNMI hourly<br/>NetCDF]
        hol[Holidays]
    end
    subgraph duckdb[DuckDB raw]
        ns_raw[ns_services<br/>ns_disruptions<br/>ns_stations]
        knmi_raw[knmi_weather]
        knmi_clean[knmi_weather_clean<br/>knmi_stations]
    end
    subgraph dbt[dbt]
        stg[staging]
        int[intermediate]
        marts[marts]
    end
    rdt -- load_ns.py --> ns_raw
    knmi -- knmi_extract.py --> knmi_raw -- clean_knmi.py --> knmi_clean
    hol -- build_calendar_seeds.py --> seeds[dbt seeds]
    ns_raw --> stg
    knmi_clean --> stg
    seeds --> int
    stg --> int --> marts
    marts -- analysis/queries --> charts[charts]
    marts -- build_extract.py --> parquet[Parquet extract] --> app[Streamlit dashboard]
```

- **staging** types and renames each source; **intermediate** matches every station to its nearest weather station and builds the calendar; **marts** is a star schema: `fct_train_stops` (one row per stop, with its delay, the weather in that hour and any active disruption) plus `dim_station`, `dim_route`, `dim_date` and `bridge_stop_disruption`.
- **Quality:** 118 dbt tests, plus [`analysis/verify/verify_joins.py`](analysis/verify/verify_joins.py), which re-derives the weather and disruption joins independently on every run.
- **Dashboard:** [`dashboard/app.py`](dashboard/app.py) reads a ~200 KB Parquet extract in `dashboard/data/`, so it runs without the database.

## Run it
Requires Python 3.12+, [uv](https://docs.astral.sh/uv/) and `wget`.

```bash
uv sync
```
```bash
mkdir -p ~/.config/knmi && echo "<your-KNMI-API-key>" > ~/.config/knmi/api_key
```
```bash
bash src/run_pipeline.sh
```

The pipeline downloads the data (~1.1 GB), loads and cleans it, runs `dbt build` and the verification, then refreshes the dbt docs, the dashboard extract and the charts. Every step is safe to re-run; the individual commands are in [`src/run_pipeline.sh`](src/run_pipeline.sh).

To refresh the published dataset, export it to `data/publish/` and upload a new version to each site:
```bash
uv run src/publish_dataset.py --kaggle-id devalpatel01/ns-train-delays
```
```bash
uvx --from huggingface_hub hf upload Deval025/ns-train-delays data/publish . --repo-type dataset --exclude dataset-metadata.json
```
```bash
uvx --with six kaggle datasets version -p data/publish -m "Yearly refresh"
```

To open the dashboard locally:
```bash
uv run streamlit run dashboard/app.py
```

**Settings:** `SERVICES_START_YEAR` (default 2023) sets how many years of stops to download; `NS_DATA_DIR` moves the data out of `data/`.

**Yearly refresh:** each year's files appear in early January, so a cron job runs the pipeline on 15 January. It updates committed files but never commits them; push them to refresh the live dashboard and docs.
```
0 12 15 1 * /bin/bash "/path/to/NS-delay-dashboard/src/run_pipeline.sh" >> "/path/to/NS-delay-dashboard/data/pipeline.log" 2>&1
```

## License
- **Code:** [MIT](LICENSE).
- **Data:** the published dataset, the dashboard extract and the charts are licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). They are derived from, and credit, these sources; this project cleaned, joined and aggregated them:
  - train services and disruptions: [Rijden de Treinen](https://www.rijdendetreinen.nl/en/open-data), CC BY 4.0
  - stations: [Rijden de Treinen](https://www.rijdendetreinen.nl/en/open-data/stations), CC0
  - hourly weather: [KNMI](https://dataplatform.knmi.nl/dataset/hourly-in-situ-meteorological-observations-validated-1-0), CC BY 4.0
  - school holidays: [Rijksoverheid](https://opendata.rijksoverheid.nl/); public holidays: the [`holidays`](https://github.com/vacanza/holidays) package

---
Built with help from [Claude Code](https://claude.com/claude-code).
