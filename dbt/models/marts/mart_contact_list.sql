-- Slipping households in the order a marketing manager should contact them: most spend lost first.
select
    row_number() over (order by status.spend_change, status.household_id) as contact_rank,
    status.household_id,
    status.status,
    segments.segment,
    status.spend_jan_mar,
    status.spend_oct_dec,
    -status.spend_change as spend_lost,
    segments.days_since_last_basket,
    coalesce(mailings.campaigns_sent, 0) as campaigns_sent,
    coalesce(mailings.used_a_coupon, false) as used_a_coupon,
    sum(-status.spend_change) over (order by status.spend_change, status.household_id)
        / sum(-status.spend_change) over () as running_share_of_loss
from {{ ref('mart_household_status') }} as status
inner join {{ ref('mart_household_segments') }} as segments using (household_id)
left join (
    select household_id, count(*) as campaigns_sent, max(case when used_a_coupon then 1 else 0 end) = 1 as used_a_coupon
    from {{ ref('fct_campaign_mailings') }}
    group by 1
) as mailings using (household_id)
where status.is_slipping
