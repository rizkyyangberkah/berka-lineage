with src as (
    select
        cast(client_id as int)                  as client_id,
        birth_number,
        cast(substr(birth_number, 3, 2) as int) as raw_month,
        cast(district_id as int)                as district_id
    from {{ source('berka', 'client') }}
)

select
    client_id,
    birth_number,
    case when raw_month > 50 then 'F' else 'M' end as sex,
    make_date(1900 + cast(substr(birth_number, 1, 2) as int),
              case when raw_month > 50 then raw_month - 50 else raw_month end,
              cast(substr(birth_number, 5, 2) as int))    as birth_date,
    district_id
from src
