-- One row per day, 2011 through 2026, with Dutch public and school holidays.
-- School holidays are only known from school year 2019-2020 (1 Aug 2019);
-- earlier days have NULL school-holiday columns.
with days as (
    select cast(day as date) as calendar_date
    from range(date '2011-01-01', date '2027-01-01', interval 1 day) as t(day)
),

public_holidays as (
    select holiday_date, holiday_name
    from {{ ref('public_holidays') }}
),

school_holiday_days as (
    select
        d.calendar_date,
        count(distinct s.region)          as school_regions_on_holiday,
        string_agg(distinct s.holiday_name, ', ') as school_holiday_name
    from days as d
    join {{ ref('school_holidays') }} as s
      on d.calendar_date between s.start_date and s.end_date
    group by d.calendar_date
)

select
    d.calendar_date,
    year(d.calendar_date)                         as year,
    month(d.calendar_date)                        as month,
    isodow(d.calendar_date)                       as iso_day_of_week,   -- 1 = Monday
    dayname(d.calendar_date)                      as day_name,
    isodow(d.calendar_date) >= 6                  as is_weekend,
    p.holiday_date is not null                    as is_public_holiday,
    p.holiday_name                                as public_holiday_name,
    case when d.calendar_date >= date '2019-08-01'
         then coalesce(s.school_regions_on_holiday, 0) end
                                                  as school_regions_on_holiday,
    case when d.calendar_date >= date '2019-08-01'
         then coalesce(s.school_regions_on_holiday, 0) > 0 end
                                                  as is_school_holiday_any_region,
    s.school_holiday_name,
    -- A normal working day: not a weekend and not a public holiday
    isodow(d.calendar_date) < 6 and p.holiday_date is null
                                                  as is_working_day
from days as d
left join public_holidays as p on p.holiday_date = d.calendar_date
left join school_holiday_days as s using (calendar_date)
