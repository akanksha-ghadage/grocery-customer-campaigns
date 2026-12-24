-- The source repeats 4,872 rows exactly. Left in, they would double-count products per coupon.
select distinct campaign_id, coupon_upc, product_id
from {{ source('raw', 'coupons') }}
