-- Q5. When are trains least reliable? Punctuality by hour of day, for
-- working days vs weekends/holidays and school holidays.
select
    f.planned_hour_local                               as hour,
    case when d.is_working_day and not coalesce(d.is_school_holiday_any_region, false)
              then 'working day'
         when d.is_working_day then 'working day (school holiday)'
         else 'weekend / public holiday' end           as day_type,
    count(*)                                           as stops,
    round(100 * avg(f.is_punctual::int), 1)            as punctuality_pct,
    round(100 * avg(f.is_cancelled::int), 2)           as cancellation_pct
from marts.fct_train_stops as f
join marts.dim_date as d on d.calendar_date = f.service_date
where f.is_rail_service
  and f.planned_hour_local is not null
group by all
order by day_type, hour
