-- Every stop in the bridge must have exactly one primary disruption.
select stop_id
from {{ ref('bridge_stop_disruption') }}
group by stop_id
having count(*) filter (where is_primary) <> 1
