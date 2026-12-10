"""NS Delay Dashboard: when, where and why are Dutch trains unreliable?

Reads the small Parquet extract in dashboard/data/ (built by build_extract.py
from the dbt marts), so it runs anywhere without the 65M-row database.

Run locally: uv run streamlit run dashboard/app.py
"""

from pathlib import Path

import altair as alt
import pandas as pd
import pydeck as pdk
import streamlit as st


DATA_DIR = Path(__file__).parent / "data"

# Reference palette (light mode)
BLUE = "#2a78d6"
SERIES = ["#2a78d6", "#eb6834", "#1baf7a"]
TEXT_SECONDARY = "#52514e"
GRID = "#e4e3df"
# Sequential blue ramp, light -> dark (ordinal steps start at 250 for contrast)
RAMP = ["#86b6ef", "#5598e7", "#2a78d6", "#1c5cab", "#104281"]
PUNCTUAL_DEF = "Punctual = not cancelled and less than 3 minutes late (NS definition)."

st.set_page_config(page_title="NS Delay Dashboard", page_icon="🚆", layout="wide")


# --------------------------------------------------
# Data
# --------------------------------------------------

@st.cache_data
def load(name):
    return pd.read_parquet(DATA_DIR / f"{name}.parquet")


def pct(numerator, denominator):
    return 100 * numerator / denominator if denominator else float("nan")


def rates(df, by):
    """Sum counts over the selected years and recompute percentages."""
    out = df.groupby(by, as_index=False)[["stops", "punctual", "cancelled"]].sum()
    out["punctuality_pct"] = 100 * out.punctual / out.stops
    out["cancellation_pct"] = 100 * out.cancelled / out.stops
    return out


def axis_style(chart):
    return (chart
            .configure_view(stroke=None)
            .configure_axis(gridColor=GRID, domainColor=GRID, labelColor=TEXT_SECONDARY,
                            titleColor=TEXT_SECONDARY, tickColor=GRID)
            .configure_legend(labelColor=TEXT_SECONDARY, titleColor=TEXT_SECONDARY, orient="top",
                              labelLimit=260))


def hbar(df, y, x, x_title, tooltip, fmt=".1f", x_domain=None):
    """Thin single-series horizontal bars with hover tooltips and value labels."""
    base = alt.Chart(df).encode(
        y=alt.Y(f"{y}:N", sort=None, title=None, axis=alt.Axis(labelLimit=320)),
        x=alt.X(f"{x}:Q", title=x_title,
                scale=alt.Scale(domain=x_domain) if x_domain else alt.Undefined),
        tooltip=tooltip,
    )
    bars = base.mark_bar(color=BLUE, cornerRadiusEnd=4, height={"band": 0.6})
    labels = base.mark_text(align="left", dx=4, color=TEXT_SECONDARY).encode(
        text=alt.Text(f"{x}:Q", format=fmt))
    return axis_style((bars + labels).properties(
        height=max(160, 28 * len(df)), padding={"left": 12, "right": 12}))


station_year = load("station_year")
route_year = load("route_year")
month = load("month")
hour_daytype = load("hour_daytype")
weather = load("weather")
causes = load("causes")
propagation = load("propagation")

all_years = sorted(month.year.unique())


# --------------------------------------------------
# Header and filters
# --------------------------------------------------

st.title("When, where and why are Dutch trains unreliable?")
st.caption(
    f"Rijden de Treinen per-stop data {all_years[0]}–{all_years[-1]} (rail services only), "
    "KNMI hourly weather and Dutch holidays. " + PUNCTUAL_DEF
)

with st.sidebar:
    st.header("Filters")
    years = st.multiselect("Years", all_years, default=all_years)
    if not years:
        st.warning("Select at least one year.")
        st.stop()
    st.markdown(
        "Built with DuckDB, dbt and Streamlit. "
        "[Source code](https://github.com/deval025/NS-delay-dashboard) · "
        "Dataset: [Hugging Face](https://huggingface.co/datasets/Deval025/ns-train-delays), "
        "[Kaggle](https://www.kaggle.com/datasets/devalpatel01/ns-train-delays)"
    )
    # CC BY 4.0 requires crediting the sources wherever the data is shown
    st.caption(
        "Data: [Rijden de Treinen](https://www.rijdendetreinen.nl/en/open-data) and "
        "[KNMI](https://dataplatform.knmi.nl/), "
        "[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); processed by this project."
    )

def in_years(df):
    return df[df.year.isin(years)]


# KPI row (deltas compare with the year before when a single year is selected)
def kpis(df):
    return {
        "punctuality": pct(df.punctual.sum(), df.stops.sum()),
        "cancellation": pct(df.cancelled.sum(), df.stops.sum()),
        "stops": df.stops.sum(),
    }

current = kpis(in_years(month))
previous = None
if len(years) == 1 and years[0] - 1 in all_years:
    previous = kpis(month[month.year == years[0] - 1])

delay = in_years(station_year)
avg_delay = delay.delay_minutes.sum() / (delay.stops.sum() - delay.cancelled.sum())

c1, c2, c3, c4 = st.columns(4)
c1.metric("Punctuality", f"{current['punctuality']:.1f}%",
          f"{current['punctuality'] - previous['punctuality']:+.1f} pt vs {years[0] - 1}" if previous else None)
c2.metric("Cancelled stops", f"{current['cancellation']:.1f}%",
          f"{current['cancellation'] - previous['cancellation']:+.1f} pt vs {years[0] - 1}" if previous else None,
          delta_color="inverse")
c3.metric("Train stops", f"{current['stops'] / 1e6:.1f}M")
c4.metric("Average delay (min)", f"{avg_delay:.2f}", help="Mean delay of stops that were not cancelled.")

tab_trend, tab_where, tab_weather, tab_causes, tab_spread, tab_when = st.tabs(
    ["Trend", "Where", "Weather", "Causes", "Knock-on delays", "When"]
)


# --------------------------------------------------
# Trend
# --------------------------------------------------

with tab_trend:
    st.subheader("Punctuality per month")
    m = in_years(month).copy()
    m["punctuality_pct"] = 100 * m.punctual / m.stops
    m["cancellation_pct"] = 100 * m.cancelled / m.stops
    line = alt.Chart(m).mark_line(color=BLUE, strokeWidth=2, point=alt.OverlayMarkDef(size=40)).encode(
        x=alt.X("month:T", title=None),
        y=alt.Y("punctuality_pct:Q", title="Punctuality (%)", scale=alt.Scale(zero=False)),
        tooltip=[alt.Tooltip("month:T", format="%B %Y", title="Month"),
                 alt.Tooltip("punctuality_pct:Q", format=".1f", title="Punctuality %"),
                 alt.Tooltip("cancellation_pct:Q", format=".1f", title="Cancelled %"),
                 alt.Tooltip("stops:Q", format=",", title="Stops")],
    ).properties(height=320)
    st.altair_chart(axis_style(line), width="stretch")
    st.caption("All operators combined. Yearly punctuality rose only slightly (84.7% in 2023 to 85.6% in 2025).")


# --------------------------------------------------
# Where
# --------------------------------------------------

with tab_where:
    stations = rates(in_years(station_year)[lambda d: d.is_dutch & d.latitude.notna()],
                     ["station_code", "station_name", "latitude", "longitude"])
    min_stops = st.slider("Minimum stops per selected period", 1_000, 100_000, 20_000 * len(years),
                          step=1_000, help="Hides small halts, whose punctuality swings with few trains.")
    stations = stations[stations.stops >= min_stops]

    left, right = st.columns([3, 2])
    with left:
        st.subheader("Punctuality by station")
        # Darker = less punctual, in five equal-count bins
        stations["bin"] = pd.qcut(stations.punctuality_pct.rank(method="first"), 5, labels=False)
        stations["color"] = stations.bin.map(lambda b: list(int(RAMP[4 - b][i:i + 2], 16) for i in (1, 3, 5)))
        stations["radius"] = 400 + 1500 * (stations.stops / stations.stops.max()) ** 0.5
        stations["label"] = stations.punctuality_pct.map("{:.1f}%".format)
        layer = pdk.Layer(
            "ScatterplotLayer", stations, get_position=["longitude", "latitude"],
            get_fill_color="color", get_radius="radius", pickable=True,
            radius_min_pixels=4, radius_max_pixels=16,
            stroked=True, get_line_color=[252, 252, 251], line_width_min_pixels=1,
        )
        st.pydeck_chart(pdk.Deck(
            layers=[layer],
            initial_view_state=pdk.ViewState(latitude=52.15, longitude=5.3, zoom=6.3),
            tooltip={"text": "{station_name}\nPunctuality: {label}\nStops: {stops}"},
            map_style="light",
        ))
        st.caption("Darker = less punctual (five equal-sized groups). Bigger = more stops. Hover for details.")

    with right:
        st.subheader("Least punctual stations")
        worst = stations.nsmallest(15, "punctuality_pct")
        st.altair_chart(hbar(
            worst, "station_name", "punctuality_pct", "Punctuality (%)",
            [alt.Tooltip("station_name:N", title="Station"),
             alt.Tooltip("punctuality_pct:Q", format=".1f", title="Punctuality %"),
             alt.Tooltip("cancellation_pct:Q", format=".1f", title="Cancelled %"),
             alt.Tooltip("stops:Q", format=",", title="Stops")],
            x_domain=[0, 100]), width="stretch")

    st.subheader("Least punctual routes")
    international = st.toggle("International routes", value=False,
                              help="International routes are much less punctual, so they are shown separately.")
    routes = in_years(route_year)
    routes = routes[routes.is_international == international]
    routes = routes.groupby(["route_id", "route_name"], as_index=False)[
        ["services", "stops", "punctual", "cancelled"]].sum()
    routes = routes[routes.services >= 1_000 * len(years)]
    routes["punctuality_pct"] = 100 * routes.punctual / routes.stops
    routes["cancellation_pct"] = 100 * routes.cancelled / routes.stops
    st.altair_chart(hbar(
        routes.nsmallest(10, "punctuality_pct"), "route_name", "punctuality_pct", "Punctuality (%)",
        [alt.Tooltip("route_name:N", title="Route"),
         alt.Tooltip("punctuality_pct:Q", format=".1f", title="Punctuality %"),
         alt.Tooltip("cancellation_pct:Q", format=".1f", title="Cancelled %"),
         alt.Tooltip("services:Q", format=",", title="Services")],
        x_domain=[0, 100]), width="stretch")
    st.caption("Origin–destination routes with at least 1,000 services per selected year.")

    with st.expander("All stations as a table"):
        st.dataframe(
            stations.sort_values("punctuality_pct")[
                ["station_name", "station_code", "punctuality_pct", "cancellation_pct", "stops"]],
            hide_index=True, width="stretch",
            column_config={
                "punctuality_pct": st.column_config.NumberColumn("Punctuality %", format="%.1f"),
                "cancellation_pct": st.column_config.NumberColumn("Cancelled %", format="%.1f"),
                "stops": st.column_config.NumberColumn("Stops", format="%d"),
            })


# --------------------------------------------------
# Weather
# --------------------------------------------------

with tab_weather:
    st.subheader("How does the delay rate differ in rain, wind, heat, frost and snow?")
    w = in_years(weather).groupby(["factor", "level_sort", "level"], as_index=False)[["stops", "delayed"]].sum()
    w["delay_rate_pct"] = 100 * w.delayed / w.stops
    normal = w[w.factor == "Normal weather"].iloc[0]
    w = w[w.factor != "Normal weather"].sort_values(["factor", "level_sort"])
    w["relative"] = w.delay_rate_pct / normal.delay_rate_pct

    cols = st.columns(2)
    for i, factor in enumerate(["Wind gusts", "Temperature", "Rain", "Snow"]):
        part = w[w.factor == factor]
        bars = alt.Chart(part).mark_bar(color=BLUE, cornerRadiusEnd=4, height={"band": 0.6}).encode(
            y=alt.Y("level:N", sort=list(part.level), title=None, axis=alt.Axis(labelLimit=220)),
            x=alt.X("relative:Q", title="× normal-weather delay rate", scale=alt.Scale(domain=[0, 2.3]),
                    axis=alt.Axis(tickCount=5)),
            tooltip=[alt.Tooltip("level:N", title=factor),
                     alt.Tooltip("relative:Q", format=".2f", title="× normal"),
                     alt.Tooltip("delay_rate_pct:Q", format=".1f", title="Delay rate %"),
                     alt.Tooltip("stops:Q", format=",", title="Stops")],
        )
        labels = bars.mark_text(align="left", dx=4, color=TEXT_SECONDARY).encode(
            text=alt.Text("relative:Q", format=".2f"))
        rule = alt.Chart(pd.DataFrame({"x": [1]})).mark_rule(
            color=TEXT_SECONDARY, strokeDash=[3, 3]).encode(x="x:Q")
        with cols[i % 2]:
            st.markdown(f"**{factor}**")
            st.altair_chart(axis_style((bars + labels + rule).properties(
                                height=max(140, 40 * len(part) + 30), padding={"left": 12, "right": 12})),
                            width="stretch")
    st.caption(
        f"Delay rate = share of stops cancelled or ≥ 3 min late. Normal weather (dashed line): dry, gusts "
        f"< 10 m/s, 0–25 °C, no snow, with {normal.delay_rate_pct:.1f}% delayed. Weather is taken at the nearest "
        "KNMI station for the hour the stop was scheduled. These comparisons show association, not cause: "
        "weather moves together with season, time of day and NS's own timetable changes."
    )


# --------------------------------------------------
# Causes
# --------------------------------------------------

with tab_causes:
    st.subheader("Which disruption causes cost the most delay minutes?")
    c = in_years(causes).groupby(["cause_group", "cause"], as_index=False)[
        ["disruptions", "affected_stops", "delay_minutes", "cancelled_stops"]].sum()
    c["share_pct"] = 100 * c.delay_minutes / c.delay_minutes.sum()
    c["minutes_per_disruption"] = c.delay_minutes / c.disruptions
    c["cause"] = c.cause.str.capitalize()
    measure = st.radio("Rank by", ["Total delay minutes", "Minutes per disruption", "Cancelled stops"],
                       horizontal=True)
    column = {"Total delay minutes": "delay_minutes", "Minutes per disruption": "minutes_per_disruption",
              "Cancelled stops": "cancelled_stops"}[measure]
    if column == "minutes_per_disruption":
        c = c[c.disruptions >= 20]  # avoid one-off causes topping the list
    st.altair_chart(hbar(
        c.nlargest(12, column), "cause", column, measure,
        [alt.Tooltip("cause:N", title="Cause"), alt.Tooltip("cause_group:N", title="Group"),
         alt.Tooltip("delay_minutes:Q", format=",.0f", title="Delay minutes"),
         alt.Tooltip("share_pct:Q", format=".1f", title="Share of minutes %"),
         alt.Tooltip("disruptions:Q", format=",", title="Disruptions"),
         alt.Tooltip("cancelled_stops:Q", format=",", title="Cancelled stops")],
        fmt=",.0f"), width="stretch")
    st.caption("Counted at stops scheduled at an affected station while the disruption was active. "
               "Cancelled stops have no delay minutes, so they are ranked separately. "
               "'Minutes per disruption' only includes causes with 20 or more disruptions.")


# --------------------------------------------------
# Knock-on delays
# --------------------------------------------------

with tab_spread:
    st.subheader("Does a late hour on a route predict a late next hour?")
    p = in_years(propagation).groupby("late_now", as_index=False)[["pairs", "next_late"]].sum()
    p["next_late_pct"] = 100 * p.next_late / p.pairs
    late = p.loc[p.late_now, "next_late_pct"].iloc[0]
    on_time = p.loc[~p.late_now, "next_late_pct"].iloc[0]
    a, b, ratio = st.columns(3)
    a.metric("Next hour late, after a late hour", f"{late:.1f}%")
    b.metric("Next hour late, after an on-time hour", f"{on_time:.1f}%")
    ratio.metric("Risk ratio", f"{late / on_time:.1f}×")
    p["label"] = p.late_now.map({True: "This hour was late", False: "This hour was on time"})
    st.altair_chart(hbar(
        p.sort_values("late_now", ascending=False), "label", "next_late_pct",
        "Chance the next hour on the same route is late (%)",
        [alt.Tooltip("label:N", title="Condition"),
         alt.Tooltip("next_late_pct:Q", format=".1f", title="Next hour late %"),
         alt.Tooltip("pairs:Q", format=",", title="Hour pairs")],
        x_domain=[0, 100]), width="stretch")
    st.caption("Per route, day and hour (≥ 5 stops), an hour is 'late' when ≥ 20% of its stops are ≥ 3 min "
               "late. Part of the carry-over is a shared cause (the same storm or disruption).")


# --------------------------------------------------
# When
# --------------------------------------------------

with tab_when:
    st.subheader("Punctuality by hour of day")
    h = rates(in_years(hour_daytype), ["hour", "day_type"])
    h = h[h.hour.between(5, 23)]
    order = ["working day", "working day (school holiday)", "weekend / public holiday"]
    lines = alt.Chart(h).mark_line(strokeWidth=2, point=alt.OverlayMarkDef(size=40)).encode(
        x=alt.X("hour:O", title="Hour of day (local, scheduled)", axis=alt.Axis(labelAngle=0)),
        y=alt.Y("punctuality_pct:Q", title="Punctuality (%)", scale=alt.Scale(zero=False)),
        color=alt.Color("day_type:N", title=None, sort=order,
                        scale=alt.Scale(domain=order, range=SERIES)),
        tooltip=[alt.Tooltip("day_type:N", title="Day type"), alt.Tooltip("hour:O", title="Hour"),
                 alt.Tooltip("punctuality_pct:Q", format=".1f", title="Punctuality %"),
                 alt.Tooltip("cancellation_pct:Q", format=".1f", title="Cancelled %"),
                 alt.Tooltip("stops:Q", format=",", title="Stops")],
    )
    # Direct labels at the line ends, pushed apart when lines end close together
    ends = h[h.hour == 23].sort_values("punctuality_pct").copy()
    min_gap = 0.07 * (h.punctuality_pct.max() - h.punctuality_pct.min())
    label_y = []
    for value in ends.punctuality_pct:
        label_y.append(max(value, label_y[-1] + min_gap) if label_y else value)
    ends["label_y"] = label_y
    ends = alt.Chart(ends).mark_text(align="left", dx=8, color="#0b0b0b").encode(
        x="hour:O", y="label_y:Q", text="day_type:N")
    st.altair_chart(axis_style((lines + ends).properties(height=380, padding={"right": 170})),
                    width="stretch")
    st.caption("School-holiday weekdays: at least one of the three school regions on holiday.")
