-- Q2. How much do rain, wind, heat and frost raise the delay rate?
-- Delay rate = share of stops cancelled or >= 3 min late. Each condition is
-- compared with the rate in "normal" weather: dry, gusts < 10 m/s,
-- 0–25 °C, no snow. Rail services at Dutch stations with weather data only.
with stops as (
    select
        not is_punctual as is_delayed,
        -- Cancelled stops have no meaningful delay; leave them out of the average
        case when not is_cancelled then delay_min end as delay_min,
        precipitation_mm,
        wind_gust_ms,
        temperature_c,
        is_snow
    from marts.fct_train_stops
    where is_rail_service
      and temperature_c is not null
      and precipitation_mm is not null
      and wind_gust_ms is not null
),

labelled as (
    select
        is_delayed,
        delay_min,
        list_value(
            {'factor': 'Rain', 'level':
                case when precipitation_mm = 0   then '0 dry'
                     when precipitation_mm < 1   then '1 light (<1 mm/h)'
                     when precipitation_mm < 4   then '2 moderate (1–4 mm/h)'
                     else                             '3 heavy (>=4 mm/h)' end},
            {'factor': 'Wind gusts', 'level':
                case when wind_gust_ms < 10 then '0 calm (<10 m/s)'
                     when wind_gust_ms < 15 then '1 breezy (10–15 m/s)'
                     when wind_gust_ms < 20 then '2 strong (15–20 m/s)'
                     else                        '3 storm (>=20 m/s)' end},
            {'factor': 'Temperature', 'level':
                case when temperature_c < -5 then '0 hard frost (<-5 °C)'
                     when temperature_c < 0  then '1 frost (-5–0 °C)'
                     when temperature_c < 25 then '2 normal (0–25 °C)'
                     when temperature_c < 30 then '3 warm (25–30 °C)'
                     else                         '4 hot (>=30 °C)' end},
            {'factor': 'Snow', 'level':
                case when is_snow then '1 snow' else '0 no snow' end}
        ) as conditions,
        precipitation_mm = 0 and wind_gust_ms < 10
            and temperature_c between 0 and 25 and not coalesce(is_snow, false)
                                                         as is_normal_weather
    from stops
),

baseline as (
    select avg(is_delayed::int) as normal_delay_rate
    from labelled
    where is_normal_weather
),

by_condition as (
    select
        c.factor,
        c.level,
        count(*)                  as stops,
        avg(is_delayed::int)      as delay_rate,
        avg(delay_min)            as avg_delay_min
    from labelled, unnest(conditions) as t(c)
    group by all
)

select
    c.factor,
    substr(c.level, 3)                                 as level,
    c.stops,
    round(100 * c.delay_rate, 2)                       as delay_rate_pct,
    round(c.avg_delay_min, 2)                            as avg_delay_min,
    round(100 * b.normal_delay_rate, 2)                as normal_weather_delay_rate_pct,
    round(c.delay_rate / b.normal_delay_rate, 2)       as relative_to_normal
from by_condition as c, baseline as b
order by c.factor, c.level
