-- One row per shopping trip.
select
    basket_id,
    household_id,
    store_id,
    min(purchased_at) as purchased_at,
    min(purchase_date) as purchase_date,
    count(*) as product_lines,
    sum(spend) as spend,
    sum(store_discount) as store_discount,
    sum(coupon_discount) as coupon_discount,
    sum(coupon_match_discount) as coupon_match_discount
from {{ ref('fct_purchase_lines') }}
group by 1, 2, 3
