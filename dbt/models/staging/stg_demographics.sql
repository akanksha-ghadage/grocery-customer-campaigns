select
    household_id,
    age as age_band,
    income as income_band,
    coalesce(home_ownership, 'Unknown') as home_ownership,
    coalesce(marital_status, 'Unknown') as marital_status,
    household_size,
    household_comp as household_type,
    kids_count
from {{ source('raw', 'demographics') }}
