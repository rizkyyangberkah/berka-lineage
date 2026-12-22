-- column meanings from the original dataset description; '?' marks missing values
select
    cast(A1 as int)                as district_id,
    A2                             as district_name,
    A3                             as region,
    cast(A4 as int)                as inhabitants,
    cast(A11 as int)               as avg_salary,
    try_cast(A13 as decimal(5, 2)) as unemployment_rate_96,
    cast(A14 as int)               as entrepreneurs_per_1000,
    try_cast(A16 as int)           as crimes_96
from {{ source('berka', 'district') }}
