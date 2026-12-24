select
    household_id,
    store_id,
    basket_id,
    product_id,
    quantity,
    sales_value as spend,
    retail_disc as store_discount,
    coupon_disc as coupon_discount,
    coupon_match_disc as coupon_match_discount,
    transaction_timestamp as purchased_at,
    transaction_timestamp::date as purchase_date
from {{ source('raw', 'purchases') }}
