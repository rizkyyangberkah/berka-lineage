-- regulatory-style report: credit quality per region
select
    region,
    count(*)                                               as n_loans,
    count(*) filter (where is_default)                     as n_defaults,
    round(avg(case when is_default then 1 else 0 end), 4)  as default_rate,
    sum(amount)                                            as total_amount
from {{ ref('fct_loans') }}
group by region
