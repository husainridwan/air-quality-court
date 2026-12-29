-- any row returned is a disagreement between the SQL model and the Python scorer
select *
from {{ ref('mart_city_score') }} as d
full outer join {{ source('pipeline', 'score_by_city') }} as p
    using (city_id, basis, lead_bucket)
where d.n_readings is distinct from p.n_readings
   or d.n_sensors is distinct from p.n_sensors
   or d.enough is distinct from p.enough
   or abs(d.mae - p.mae) > 1e-6
   or abs(d.bias - p.bias) > 1e-6
   or abs(d.rmse - p.rmse) > 1e-6
