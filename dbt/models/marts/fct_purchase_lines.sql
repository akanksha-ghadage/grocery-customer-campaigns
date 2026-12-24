-- One row per product in a basket.
select
    basket_id || '-' || product_id as purchase_line_id,
    basket_id,
    household_id,
    store_id,
    product_id,
    purchased_at,
    purchase_date,
    quantity,
    spend,
    store_discount,
    coupon_discount,
    coupon_match_discount
from {{ ref('stg_purchases') }}
