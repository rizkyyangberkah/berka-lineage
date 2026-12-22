select
    c.client_id,
    sha256(c.birth_number)                                                 as client_key,
    c.sex,
    year(c.birth_date)                                                     as birth_year,
    date_diff('year', c.birth_date, date '{{ var("observation_date") }}')  as age,
    d.district_name,
    d.region
from {{ ref('stg_clients') }} as c
left join {{ ref('stg_districts') }} as d using (district_id)
