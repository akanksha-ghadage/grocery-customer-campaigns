select *
from (
    select
        (select count(*) from {{ ref('mart_contact_list') }}) as listed,
        (select count(*) from {{ ref('mart_household_status') }} where is_slipping) as slipping,
        (select sum(spend_lost) from {{ ref('mart_contact_list') }}) as listed_loss,
        (select sum(spend_jan_mar - spend_oct_dec) from {{ ref('mart_household_status') }} where is_slipping) as loss
) as totals
where listed <> slipping or listed_loss <> loss
