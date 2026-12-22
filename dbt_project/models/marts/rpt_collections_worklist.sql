-- list for the collections team: running loans where the client is in debt
with latest_balance as (
    select account_id, arg_max(end_balance, month) as current_balance
    from {{ ref('int_account_monthly_balances') }}
    group by account_id
),

income_source as (
    -- where the client's regular income comes from (most frequent sender)
    select
        account_id,
        mode(counterparty_bank)    as income_bank,
        mode(counterparty_account) as income_account
    from {{ ref('stg_transactions') }}
    where operation = 'incoming_transfer'
    group by account_id
)

select
    f.loan_id,
    f.owner_client_id,
    f.owner_age_at_grant,
    f.district_name,
    f.monthly_payment,
    lb.current_balance,
    s.income_bank,
    s.income_account
from {{ ref('fct_loans') }} as f
left join latest_balance as lb on lb.account_id = f.account_id
left join income_source  as s  on s.account_id = f.account_id
where f.loan_status = 'running_in_debt'
