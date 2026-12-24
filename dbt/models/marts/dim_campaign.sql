select
    campaigns.campaign_id,
    campaigns.campaign_type,
    campaigns.start_date,
    campaigns.end_date,
    campaigns.end_date - campaigns.start_date + 1 as days_long,
    campaigns.start_date >= '2017-01-01' and campaigns.end_date <= '2017-12-31' as is_fully_in_data,
    count(distinct coupons.coupon_upc) as coupons_offered,
    count(distinct coupons.product_id) as products_covered
from {{ ref('stg_campaigns') }} as campaigns
left join {{ ref('stg_coupon_products') }} as coupons using (campaign_id)
group by 1, 2, 3, 4
