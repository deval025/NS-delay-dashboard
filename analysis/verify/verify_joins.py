"""Re-derive the hardest joins WITHOUT dbt and compare with the fact table.

For a fixed sample of stops (half random Dutch stops, half stops inside a
disruption), every value below is computed a second way, by different code,
from the original data:

  1. nearest KNMI station per variable  -> distances recomputed in numpy
  2. weather values                     -> read straight from the NetCDF files
  3. disruption flag and disruption ID  -> matched in pandas from the raw text table
  4. punctual or not                    -> recomputed from the raw text fields

Exits with status 1 if anything disagrees, so the yearly pipeline stops there.

Usage: uv run analysis/verify/verify_joins.py   (after `dbt build`)
"""

import logging
import os
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import yaml
from netCDF4 import Dataset, num2date

# Logging: timestamp, level and script name on every line (set LOG_LEVEL=DEBUG for more detail)
logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("verify_joins")

PROJECT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("NS_DATA_DIR", PROJECT_DIR / "data"))
DB_PATH = DATA_DIR / "project.duckdb"

SAMPLE_PER_GROUP = 400          # random Dutch stops, and stops during a disruption
MIN_COVERAGE = 0.9              # same rule as int_ns_station__knmi_station

# The analysis window comes from dbt, so both use the same period
dbt_vars = yaml.safe_load((PROJECT_DIR / "dbt" / "dbt_project.yml").read_text())["vars"]
START = pd.Timestamp(dbt_vars["analysis_start"], tz="UTC")
END = pd.Timestamp(dbt_vars["analysis_end"], tz="UTC")


def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    a = (np.sin((p2 - p1) / 2) ** 2
         + np.cos(p1) * np.cos(p2) * np.sin(np.radians(lon2 - lon1) / 2) ** 2)
    return 2 * 6371 * np.arcsin(np.sqrt(a))


def load_sample(con):
    columns = """f.stop_id, f.station_code, f.planned_at, f.planned_at_local,
                 f.temperature_c, f.precipitation_mm, f.wind_gust_ms, f.is_rain,
                 f.disruption_id, f.is_during_disruption"""
    random_dutch = con.sql(f"""
        select {columns} from marts.fct_train_stops f join marts.dim_station s using (station_code)
        where s.is_dutch and f.planned_at is not null
        order by hash(f.stop_id, 42) limit {SAMPLE_PER_GROUP}""").df()
    in_disruption = con.sql(f"""
        select {columns} from marts.fct_train_stops f where f.is_during_disruption
        order by hash(f.stop_id, 7) limit {SAMPLE_PER_GROUP}""").df()
    return pd.concat([random_dutch, in_disruption]).drop_duplicates("stop_id")


def check_station_mapping(con, sample):
    """1. Nearest KNMI station per variable, recomputed in numpy."""
    stations = con.sql("""select code as station_code, cast(geo_lat as double) lat,
                                 cast(geo_lng as double) lon from main.ns_stations""").df()
    knmi = con.sql("select station_id, latitude lat, longitude lon from main.knmi_stations").df()
    coverage = con.sql(f"""
        select station_id, count(temperature_c) t, count(precipitation_mm) p,
               count(wind_speed_ms) w, count(is_rain) c
        from main.knmi_weather_clean
        where observed_at >= '{START.isoformat()}' and observed_at < '{END.isoformat()}'
        group by 1""").df()
    hours = (END - START) / pd.Timedelta(hours=1)
    knmi = knmi.merge(coverage, on="station_id")
    mapping = con.sql("""select station_code, temperature_station_id t, precipitation_station_id p,
                                wind_station_id w, weather_codes_station_id c
                         from intermediate.int_ns_station__knmi_station""").df().set_index("station_code")

    def nearest(code, variable):
        s = stations.loc[stations.station_code == code].iloc[0]
        candidates = knmi[knmi[variable] >= MIN_COVERAGE * hours].copy()
        candidates["d"] = haversine_km(s.lat, s.lon, candidates.lat.values, candidates.lon.values)
        return candidates.sort_values(["d", "station_id"]).iloc[0].station_id

    codes = sorted(set(sample.station_code) & set(mapping.index))
    wrong = [(c, v) for c in codes for v in "tpwc" if nearest(c, v) != mapping.loc[c, v]]
    log.info("1. Nearest weather station: %d stations x 4 variables, %d wrong", len(codes), len(wrong))
    for c, v in wrong[:10]:
        log.error("   station %s, variable %s: dbt picked %s", c, v, mapping.loc[c, v])
    return mapping, len(wrong)


def check_weather_values(sample, mapping):
    """2. Weather values, read straight from the NetCDF files."""
    cache = {}

    def series(station_id, year):
        if (station_id, year) not in cache:
            path = DATA_DIR / "KNMI_data" / str(year) / f"{station_id}.nc"
            with Dataset(path) as ds:
                t = pd.to_datetime(num2date(ds["time"][:], ds["time"].units,
                                            only_use_cftime_datetimes=False,
                                            only_use_python_datetimes=True), utc=True)
                get = lambda v: (np.ma.asarray(ds[v][0, :]).astype(float).filled(np.nan)
                                 if v in ds.variables else np.full(len(t), np.nan))
                cache[(station_id, year)] = pd.DataFrame(
                    {"T": get("T"), "RH": get("RH"), "FX": get("FX"), "W2": get("W2")}, index=t)
        return cache[(station_id, year)]

    def value(station_id, ts, variable):
        # The 1 January 00:00 hour also sits in the previous year's file
        for year in (ts.year, ts.year - 1):
            try:
                s = series(station_id, year)
            except FileNotFoundError:
                continue
            if ts in s.index:
                return s.at[ts, variable]
        return np.nan

    pairs = {"T": [], "RH": [], "FX": [], "W2": []}
    dutch = sample[sample.station_code.isin(mapping.index)]
    for r in dutch.itertuples():
        # KNMI labels an hour by its end: a 14:23 stop uses the value stamped 15:00
        ts = pd.Timestamp(r.planned_at).tz_convert("UTC").floor("h") + pd.Timedelta(hours=1)
        m = mapping.loc[r.station_code]
        pairs["T"].append((value(m.t, ts, "T"), r.temperature_c))
        pairs["RH"].append((value(m.p, ts, "RH"), r.precipitation_mm))
        pairs["FX"].append((value(m.w, ts, "FX"), r.wind_gust_ms))
        pairs["W2"].append((value(m.c, ts, "W2"), r.is_rain))

    failures = 0
    for variable, values in pairs.items():
        a = pd.to_numeric(pd.Series([v[0] for v in values]), errors="coerce").astype(float)
        b = pd.to_numeric(pd.Series([v[1] for v in values]), errors="coerce").astype(float)
        agree = int((np.isclose(a, b) | (a.isna() & b.isna())).sum())
        failures += len(values) - agree
        log.info("2. Weather %-2s vs NetCDF: %d/%d agree", variable, agree, len(values))
    return failures


def check_disruptions(con, sample):
    """3. Disruption flag and ID, matched in pandas from the raw text table."""
    raw = con.sql("select rdt_id, rdt_station_codes, start_time, end_time from main.ns_disruptions").df()
    raw = raw.dropna(subset=["rdt_station_codes", "end_time"])
    raw["start"] = pd.to_datetime(raw.start_time)
    raw["end"] = pd.to_datetime(raw.end_time)
    raw["rdt_id"] = raw.rdt_id.astype(int)
    per_station = raw.assign(code=raw.rdt_station_codes.str.split(",")).explode("code")
    per_station["code"] = per_station.code.str.strip().str.upper()
    by_code = dict(tuple(per_station.groupby("code")))

    wrong = 0
    for r in sample.itertuples():
        t = pd.Timestamp(r.planned_at_local)
        g = by_code.get(r.station_code)
        hits = g[(g.start <= t) & (t <= g.end)] if g is not None else g
        expected = (hits.sort_values(["start", "rdt_id"], ascending=False).iloc[0].rdt_id
                    if hits is not None and len(hits) else None)
        actual = None if pd.isna(r.disruption_id) else int(r.disruption_id)
        if expected != actual or (expected is not None) != bool(r.is_during_disruption):
            wrong += 1
            log.error("   stop %s at %s %s: expected disruption %s, fact table has %s",
                      r.stop_id, r.station_code, t, expected, actual)
    log.info("3. Disruption match vs raw text: %d/%d agree", len(sample) - wrong, len(sample))
    return wrong


def check_punctuality(con, sample):
    """4. Punctual or not, recomputed from the raw text fields."""
    ids = ",".join(str(i) for i in sample.stop_id)
    rows = con.sql(f"""
        select r."Stop:Arrival delay" a, r."Stop:Departure delay" d,
               r."Stop:Arrival cancelled" ac, r."Stop:Departure cancelled" dc, f.is_punctual
        from main.ns_services r join marts.fct_train_stops f on f.stop_id = r."Stop:RDT-ID"::bigint
        where r."Stop:RDT-ID"::bigint in ({ids})""").df()

    def punctual(x):
        cancelled = x.ac == "true" or x.dc == "true"
        delay = x.a if isinstance(x.a, str) else x.d
        return (not cancelled) and int(delay) < 3

    agree = sum(punctual(x) == bool(x.is_punctual) for x in rows.itertuples())
    log.info("4. Punctuality vs raw text: %d/%d agree", agree, len(rows))
    return len(rows) - agree


def main():
    con = duckdb.connect(str(DB_PATH), read_only=True)
    sample = load_sample(con)
    log.info("Sample: %d stops (%d during a disruption), window %s to %s",
             len(sample), int(sample.is_during_disruption.sum()), START.date(), END.date())

    mapping, failures = check_station_mapping(con, sample)
    failures += check_weather_values(sample, mapping)
    failures += check_disruptions(con, sample)
    failures += check_punctuality(con, sample)
    con.close()

    if failures:
        log.error("Verification FAILED: %d disagreement(s)", failures)
        sys.exit(1)
    log.info("Verification passed: the fact table matches every independent re-derivation.")


if __name__ == "__main__":
    main()
