-- Every used coupon must belong to a campaign that household was sent, or it would be lost
-- when redemptions are joined to mailings.
select redemptions.*
from {{ ref('stg_coupon_redemptions') }} as redemptions
left join {{ ref('stg_campaign_mailings') }} as mailings using (campaign_id, household_id)
where mailings.household_id is null
