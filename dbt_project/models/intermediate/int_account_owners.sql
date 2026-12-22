-- every account has exactly one OWNER disposition
select
    d.account_id,
    c.client_id   as owner_client_id,
    c.sex         as owner_sex,
    c.birth_date  as owner_birth_date,
    c.district_id as owner_district_id
from {{ ref('stg_dispositions') }} as d
join {{ ref('stg_clients') }} as c on c.client_id = d.client_id
where d.disp_type = 'owner'
