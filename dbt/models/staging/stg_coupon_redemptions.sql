select household_id, campaign_id, coupon_upc, redemption_date
from {{ source('raw', 'coupon_redemptions') }}
