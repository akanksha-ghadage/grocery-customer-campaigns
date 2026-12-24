select basket_id
from {{ ref('stg_purchases') }}
group by 1
having count(distinct household_id) > 1 or count(distinct store_id) > 1 or count(distinct purchased_at) > 1
