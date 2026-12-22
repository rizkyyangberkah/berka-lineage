select
    cast(order_id as int)          as order_id,
    cast(account_id as int)        as account_id,
    {{ clean('bank_to') }}         as counterparty_bank,
    {{ clean('account_to') }}      as counterparty_account,
    cast(amount as decimal(12, 2)) as amount,
    case {{ clean('k_symbol') }}
        when 'POJISTNE' then 'insurance'
        when 'SIPO'     then 'household'
        when 'UVER'     then 'loan_payment'
        when 'LEASING'  then 'leasing'
    end                            as purpose
from {{ source('berka', 'permanent_order') }}
