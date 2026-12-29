-- One reading against one forecast snapshot, once. A repeat would count twice in every score.
select sensor_id, observed_at, fetched_at, count(*) as n
from {{ source('pipeline', 'pairs') }}
group by sensor_id, observed_at, fetched_at
having count(*) > 1
