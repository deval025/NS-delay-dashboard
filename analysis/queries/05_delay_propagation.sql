-- Q4. Do delays propagate? Does a late hour on a route predict a late next
-- hour on the same route?
-- For every route, day and hour: share of stops >= 3 min late (cancelled
-- stops excluded). An hour counts as "late" when that share is >= 20%. We
-- then compare the chance the NEXT hour is late, given this hour was late
-- or not.
with route_hours as (
    select
        route_id,
        service_date,
        planned_hour_local                as hour,
        avg((delay_min >= 3)::int)        as late_share,
        count(*)                          as stops
    from marts.fct_train_stops
    where is_rail_service
      and not is_cancelled
      and route_id is not null
    group by all
    having count(*) >= 5
),

with_next as (
    select
        *,
        lead(late_share) over w as next_late_share,
        lead(hour)       over w as next_hour
    from route_hours
    window w as (partition by route_id, service_date order by hour)
),

pairs as (
    select
        late_share >= 0.2      as late_now,
        next_late_share >= 0.2 as late_next,
        late_share,
        next_late_share
    from with_next
    where next_hour = hour + 1     -- consecutive hours only
)

select
    count(*)                                                     as hour_pairs,
    round(100 * avg(late_next::int) filter (where late_now), 1)     as p_late_next_given_late_now_pct,
    round(100 * avg(late_next::int) filter (where not late_now), 1) as p_late_next_given_on_time_now_pct,
    round(avg(late_next::int) filter (where late_now)
          / avg(late_next::int) filter (where not late_now), 1)     as risk_ratio,
    round(corr(late_share, next_late_share), 3)                  as correlation_of_late_shares
from pairs
