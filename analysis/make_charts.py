"""Run every analysis query and draw one chart per question.

Reads  : analysis/queries/*.sql (run against the marts in project.duckdb)
Writes : docs/charts/*.png   (committed; used in the README findings)

Usage: uv run analysis/make_charts.py
"""

import logging
import os
from pathlib import Path

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

# Logging: timestamp, level and script name on every line (set LOG_LEVEL=DEBUG for more detail)
logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("make_charts")


PROJECT_DIR = Path(__file__).resolve().parents[1]
QUERY_DIR = PROJECT_DIR / "analysis" / "queries"
CHART_DIR = PROJECT_DIR / "docs" / "charts"
DATA_DIR = Path(os.environ.get("NS_DATA_DIR", PROJECT_DIR / "data"))
DB_PATH = DATA_DIR / "project.duckdb"

# Reference palette (light mode); slots 1-3 validate as a set for colour-blind readers
SURFACE = "#fcfcfb"
TEXT = "#0b0b0b"
TEXT_SECONDARY = "#52514e"
GRID = "#e4e3df"
SERIES = ["#2a78d6", "#eb6834", "#1baf7a"]

plt.rcParams.update({
    "figure.facecolor": SURFACE,
    "axes.facecolor": SURFACE,
    "axes.edgecolor": GRID,
    "axes.labelcolor": TEXT_SECONDARY,
    "axes.titlecolor": TEXT,
    "axes.titlesize": 13,
    "axes.titleweight": "bold",
    "axes.titlelocation": "left",
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "axes.axisbelow": True,
    "grid.color": GRID,
    "grid.linewidth": 0.8,
    "xtick.color": TEXT_SECONDARY,
    "ytick.color": TEXT_SECONDARY,
    "font.size": 10,
    "savefig.dpi": 150,
    "savefig.bbox": "tight",
})


def query(con, name):
    return con.execute((QUERY_DIR / name).read_text()).fetchdf()


def finish(fig, name, subtitle):
    """Add the source/definition note under the whole figure and save it."""
    fig.tight_layout()
    fig.text(0.01, -0.01, subtitle, color=TEXT_SECONDARY, fontsize=8.5,
             ha="left", va="top", wrap=True)
    path = CHART_DIR / name
    fig.savefig(path)
    plt.close(fig)
    log.info("Wrote %s", path.relative_to(PROJECT_DIR))


def hbar(ax, labels, values, fmt):
    """Thin single-series horizontal bars with a value label at each end."""
    y = range(len(labels))
    ax.barh(y, values, height=0.6, color=SERIES[0])
    ax.set_yticks(list(y), labels)
    ax.invert_yaxis()
    ax.grid(axis="y", visible=False)
    ax.tick_params(axis="y", length=0)
    for i, v in enumerate(values):
        ax.text(v, i, " " + fmt(v), va="center", fontsize=8.5, color=TEXT_SECONDARY)


def chart_stations(con):
    df = query(con, "01_station_punctuality.sql")
    latest = df[df.year == df.year.max()].sort_values("punctuality_pct")
    fig, ax = plt.subplots(figsize=(8, 5.5))
    labels = [
        f"{r.station_name}  ({'+' if r.change_pct_points >= 0 else ''}{r.change_pct_points:.1f} pt)"
        if r.change_pct_points == r.change_pct_points else r.station_name
        for r in latest.itertuples()
    ]
    hbar(ax, labels, latest.punctuality_pct, lambda v: f"{v:.1f}%")
    ax.set_xlim(0, 100)
    ax.set_xlabel("Punctuality (% of stops < 3 min late, not cancelled)")
    ax.set_title(f"15 least punctual Dutch stations, {int(df.year.max())}")
    finish(fig, "q1_worst_stations.png",
           "Stations with ≥ 20,000 rail stops a year. In brackets: change vs the year before.")


def chart_routes(con):
    df = query(con, "02_route_punctuality.sql")
    latest = df[(~df.is_international) & (df.year == df.year.max())]
    fig, ax = plt.subplots(figsize=(8, 4.8))
    hbar(ax, latest.route_name, latest.punctuality_pct, lambda v: f"{v:.1f}%")
    ax.set_xlim(0, 100)
    ax.set_xlabel("Punctuality (% of stops < 3 min late, not cancelled)")
    ax.set_title(f"10 least punctual domestic routes, {int(df.year.max())}")
    finish(fig, "q1_worst_routes.png",
           "Origin–destination routes with ≥ 1,000 services a year. International routes "
           "are ranked separately and are less punctual still (often below 55%).")


def chart_weather(con):
    df = query(con, "03_weather_effect.sql")
    factors = ["Rain", "Wind gusts", "Temperature", "Snow"]
    fig, axes = plt.subplots(2, 2, figsize=(10, 6.5))
    for ax, factor in zip(axes.flat, factors):
        part = df[df.factor == factor]
        hbar(ax, part.level, part.relative_to_normal, lambda v: f"{v:.2f}×")
        ax.axvline(1, color=TEXT_SECONDARY, linewidth=1, linestyle=(0, (3, 3)))
        ax.set_xlim(0, 2.3)
        ax.set_title(factor, fontsize=11)
    fig.suptitle("Delay rate relative to normal weather", x=0.01, ha="left",
                 fontsize=13, fontweight="bold", color=TEXT)
    finish(fig, "q2_weather_effect.png",
           f"Delay rate = share of stops cancelled or ≥ 3 min late. Normal weather (dashed line = 1×): "
           f"dry, gusts < 10 m/s, 0–25 °C, no snow ({df.normal_weather_delay_rate_pct.iloc[0]:.1f}% delayed).")


def chart_causes(con):
    df = query(con, "04_disruption_causes.sql").head(10)
    fig, ax = plt.subplots(figsize=(8, 4.8))
    hbar(ax, df.cause.str.capitalize(), df.delay_minutes / 1000,
         lambda v: f"{v:,.0f}k")
    ax.set_xlabel("Delay minutes at affected stops, 2023–2025 (thousands)")
    ax.set_title("Disruption causes that cost the most delay minutes")
    finish(fig, "q3_disruption_causes.png",
           "Minutes of delay at stops scheduled at an affected station during the disruption. "
           "Cancelled stops are not included in the minutes.")


def chart_propagation(con):
    df = query(con, "05_delay_propagation.sql").iloc[0]
    fig, ax = plt.subplots(figsize=(7, 3.2))
    labels = ["This hour was late", "This hour was on time"]
    values = [df.p_late_next_given_late_now_pct, df.p_late_next_given_on_time_now_pct]
    hbar(ax, labels, values, lambda v: f"{v:.1f}%")
    ax.set_xlim(0, 100)
    ax.set_xlabel("Chance the next hour on the same route is late (%)")
    ax.set_title(f"Delays carry over: a late hour makes the next {df.risk_ratio:.1f}× as likely to be late")
    finish(fig, "q4_delay_propagation.png",
           f"Route-hours with ≥ 5 stops; 'late' = ≥ 20% of stops ≥ 3 min late. "
           f"{int(df.hour_pairs):,} consecutive hour pairs; correlation of late shares {df.correlation_of_late_shares:.2f}.")


def chart_time(con):
    df = query(con, "06_time_patterns.sql")
    df = df[df.hour.between(5, 23)]
    order = ["working day", "working day (school holiday)", "weekend / public holiday"]
    fig, ax = plt.subplots(figsize=(9, 4.8))
    for color, day_type in zip(SERIES, order):
        part = df[df.day_type == day_type].sort_values("hour")
        ax.plot(part.hour, part.punctuality_pct, color=color, linewidth=2,
                marker="o", markersize=4, label=day_type)
        # Direct label at the line end (identity never by colour alone)
        last = part.iloc[-1]
        ax.annotate(day_type, (last.hour, last.punctuality_pct), xytext=(6, 0),
                    textcoords="offset points", va="center", fontsize=8.5, color=TEXT)
    ax.set_xticks(range(5, 24, 2))
    ax.set_xlim(5, 27.5)
    ax.set_xlabel("Hour of day (local, scheduled)")
    ax.set_ylabel("Punctuality (%)")
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncol=3,
              frameon=False, fontsize=8.5)
    ax.set_title("Punctuality dips in the rush hours on working days", pad=26)
    finish(fig, "q5_time_patterns.png",
           "Rail stops 2023–2025. School-holiday weekdays: at least one of the three school regions on holiday.")


def main():
    CHART_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH), read_only=True)
    for chart in (chart_stations, chart_routes, chart_weather,
                  chart_causes, chart_propagation, chart_time):
        chart(con)
    con.close()


if __name__ == "__main__":
    main()
