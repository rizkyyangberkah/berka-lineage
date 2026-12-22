select
    cast(card_id as int) as card_id,
    cast(disp_id as int) as disp_id,
    type                 as card_type,
    {{ yymmdd_to_date('issued') }} as issued_at
from {{ source('berka', 'card') }}
