-- end-of-month balance per account (last transaction of the month wins)
select
    account_id,
    date_trunc('month', trans_date)                        as month,
    arg_max(balance, (trans_date, trans_id))               as end_balance,
    min(balance)                                           as min_balance,
    sum(signed_amount) filter (where direction = 'credit') as total_credit,
    count(*)                                               as n_transactions
from {{ ref('stg_transactions') }}
group by account_id, date_trunc('month', trans_date)
