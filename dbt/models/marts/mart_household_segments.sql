-- Groups households by how recently, how often and how much they buy.
-- Scores are quarters of all households: 4 is the best quarter, 1 the weakest.
with activity as (
    select
        household_id,
        '2017-12-31'::date - max(purchase_date) as days_since_last_basket,
        count(*) as baskets,
        sum(spend) as spend
    from {{ ref('fct_baskets') }}
    group by 1
),

scored as (
    select
        *,
        5 - ntile(4) over (order by days_since_last_basket, household_id) as recency_score,
        ntile(4) over (order by baskets, household_id) as frequency_score,
        ntile(4) over (order by spend, household_id) as spend_score
    from activity
)

select
    household_id,
    days_since_last_basket,
    baskets,
    spend,
    recency_score,
    frequency_score,
    spend_score,
    case
        when spend_score = 4 and frequency_score >= 3 and recency_score >= 3 then 'Best customers'
        when spend_score >= 3 and recency_score <= 2 then 'High value, gone quiet'
        when spend_score >= 3 then 'Good customers'
        when recency_score >= 3 then 'Small but active'
        else 'Small and quiet'
    end as segment
from scored
