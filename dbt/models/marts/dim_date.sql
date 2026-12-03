-- One row per day, 2011–2026.
select *
from {{ ref('int_calendar__days') }}
