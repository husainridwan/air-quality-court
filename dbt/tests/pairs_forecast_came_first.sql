-- A forecast only counts if we fetched it before the moment it is judged on.
select *
from {{ source('pipeline', 'pairs') }}
where lead_hours <= 0
