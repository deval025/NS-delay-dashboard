-- Q3. Which disruption causes cost the most delay minutes?
-- For every stop during a disruption (the primary one on the fact table):
-- total delay minutes and cancelled stops. Cancellations are reported
-- separately because a cancelled stop has no delay minutes.
with by_cause as (
    select
        coalesce(disruption_cause_group, 'unknown')  as cause_group,
        coalesce(disruption_cause, 'unknown')        as cause,
        count(distinct disruption_id)                as disruptions,
        count(*)                                     as affected_stops,
        sum(delay_min) filter (where not is_cancelled) as delay_minutes,
        count(*) filter (where is_cancelled)         as cancelled_stops
    from marts.fct_train_stops
    where is_during_disruption
      and is_rail_service
    group by all
)

select
    cause_group,
    cause,
    disruptions,
    affected_stops,
    delay_minutes,
    cancelled_stops,
    round(delay_minutes / disruptions, 0)          as delay_minutes_per_disruption,
    round(100.0 * delay_minutes / sum(delay_minutes) over (), 1)
                                                   as share_of_delay_minutes_pct,
    rank() over (order by delay_minutes desc)      as rank_by_delay_minutes
from by_cause
order by delay_minutes desc
limit 15
