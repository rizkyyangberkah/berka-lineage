select
    cast(disp_id as int)    as disp_id,
    cast(client_id as int)  as client_id,
    cast(account_id as int) as account_id,
    lower(type)             as disp_type
from {{ source('berka', 'disp') }}
