select
    cast(loan_id as int)             as loan_id,
    cast(account_id as int)          as account_id,
    {{ yymmdd_to_date('date') }}     as granted_at,
    cast(amount as decimal(12, 2))   as amount,
    cast(duration as int)            as duration_months,
    cast(payments as decimal(12, 2)) as monthly_payment,
    case status
        when 'A' then 'finished_ok'
        when 'B' then 'finished_default'
        when 'C' then 'running_ok'
        when 'D' then 'running_in_debt'
    end                              as loan_status,
    status in ('B', 'D')             as is_default
from {{ source('berka', 'loan') }}
