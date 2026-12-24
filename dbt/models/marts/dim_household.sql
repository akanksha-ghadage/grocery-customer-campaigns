with households as (
    select household_id from {{ ref('stg_purchases') }}
    union
    select household_id from {{ ref('stg_demographics') }}
    union
    select household_id from {{ ref('stg_campaign_mailings') }}
)

select
    household_id,
    demographics.household_id is not null as has_demographics,
    coalesce(age_band, 'Not known') as age_band,
    coalesce(income_band, 'Not known') as income_band,
    coalesce(home_ownership, 'Not known') as home_ownership,
    coalesce(marital_status, 'Not known') as marital_status,
    coalesce(household_size, 'Not known') as household_size,
    coalesce(household_type, 'Not known') as household_type,
    coalesce(kids_count, 'Not known') as kids_count
from households
left join {{ ref('stg_demographics') }} as demographics using (household_id)
