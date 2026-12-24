-- One row per household and month, with zeros for months without a purchase.
-- Without those rows a household that stopped shopping would vanish instead of showing a drop.
with months as (
    select distinct month_start from {{ ref('dim_date') }}
),

activity as (
    select
        household_id,
        date_trunc('month', purchase_date)::date as month_start,
        count(*) as baskets,
        sum(spend) as spend
    from {{ ref('fct_baskets') }}
    group by 1, 2
)

select
    households.household_id || '-' || to_char(months.month_start, 'YYYY-MM') as household_month_id,
    households.household_id,
    months.month_start,
    coalesce(activity.baskets, 0) as baskets,
    coalesce(activity.spend, 0) as spend
from {{ ref('dim_household') }} as households
cross join months
left join activity using (household_id, month_start)
