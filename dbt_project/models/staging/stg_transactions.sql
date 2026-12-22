select
    cast(trans_id as int)                      as trans_id,
    cast(account_id as int)                    as account_id,
    {{ yymmdd_to_date('date') }}               as trans_date,
    case type when 'PRIJEM' then 'credit' else 'debit' end as direction,
    case {{ clean('operation') }}
        when 'VKLAD'          then 'cash_deposit'
        when 'PREVOD Z UCTU'  then 'incoming_transfer'
        when 'VYBER'          then 'cash_withdrawal'
        when 'VYBER KARTOU'   then 'card_withdrawal'
        when 'PREVOD NA UCET' then 'outgoing_transfer'
    end                                        as operation,
    case when type = 'PRIJEM' then 1 else -1 end
        * cast(amount as decimal(12, 2))       as signed_amount,
    cast(balance as decimal(12, 2))            as balance,
    case {{ clean('k_symbol') }}
        when 'POJISTNE'    then 'insurance'
        when 'SLUZBY'      then 'statement_fee'
        when 'UROK'        then 'interest_credited'
        when 'SANKC. UROK' then 'penalty_interest'
        when 'SIPO'        then 'household'
        when 'DUCHOD'      then 'pension'
        when 'UVER'        then 'loan_payment'
    end                                        as purpose,
    {{ clean('bank') }}                        as counterparty_bank,
    {{ clean('account') }}                     as counterparty_account
from {{ source('berka', 'trans') }}
