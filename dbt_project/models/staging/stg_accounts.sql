select
    cast(account_id as int)  as account_id,
    cast(district_id as int) as district_id,
    case frequency
        when 'POPLATEK MESICNE'   then 'monthly'
        when 'POPLATEK TYDNE'     then 'weekly'
        when 'POPLATEK PO OBRATU' then 'after_transaction'
    end                      as statement_frequency,
    {{ yymmdd_to_date('date') }} as opened_at
from {{ source('berka', 'account') }}
