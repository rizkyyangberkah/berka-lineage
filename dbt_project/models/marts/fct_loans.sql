-- one row per loan, with balance features known AT GRANT TIME only (no look-ahead leakage)
with balance_before_grant as (
    select
        l.loan_id,
        min(b.min_balance)  as min_balance_before_grant,
        avg(b.end_balance)  as avg_balance_before_grant,
        avg(b.total_credit) as avg_monthly_credit_before_grant
    from {{ ref('stg_loans') }} as l
    join {{ ref('int_account_monthly_balances') }} as b
      on b.account_id = l.account_id
     and b.month <  date_trunc('month', l.granted_at)
     and b.month >= date_trunc('month', l.granted_at) - interval 6 month
    group by l.loan_id
)

select
    l.loan_id,
    l.account_id,
    o.owner_client_id,
    l.granted_at,
    l.amount,
    l.duration_months,
    l.monthly_payment,
    l.loan_status,
    l.is_default,
    o.owner_sex,
    date_diff('year', o.owner_birth_date, l.granted_at) as owner_age_at_grant,
    d.district_name,
    d.region,
    d.avg_salary                                        as district_avg_salary,
    bb.min_balance_before_grant,
    bb.avg_balance_before_grant,
    bb.avg_monthly_credit_before_grant
from {{ ref('stg_loans') }} as l
join {{ ref('int_account_owners') }} as o on o.account_id = l.account_id
join {{ ref('stg_accounts') }} as a on a.account_id = l.account_id
left join {{ ref('stg_districts') }} as d on d.district_id = a.district_id
left join balance_before_grant as bb on bb.loan_id = l.loan_id
