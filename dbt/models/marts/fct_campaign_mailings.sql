-- One row per household and campaign it was sent.
with redemptions as (
    select
        campaign_id,
        household_id,
        count(*) as coupons_used,
        min(redemption_date) as first_used_on
    from {{ ref('stg_coupon_redemptions') }}
    group by 1, 2
)

select
    mailings.campaign_id || '-' || mailings.household_id as mailing_id,
    mailings.campaign_id,
    mailings.household_id,
    campaigns.start_date as sent_date,
    coalesce(redemptions.coupons_used, 0) as coupons_used,
    redemptions.first_used_on,
    redemptions.household_id is not null as used_a_coupon
from {{ ref('stg_campaign_mailings') }} as mailings
inner join {{ ref('dim_campaign') }} as campaigns using (campaign_id)
left join redemptions using (campaign_id, household_id)
