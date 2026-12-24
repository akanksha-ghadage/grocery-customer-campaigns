-- One row per household: is it spending less at the end of the year than at the start?
with spend as (
    select
        household_id,
        sum(spend) as spend_year,
        coalesce(sum(spend) filter (where month_start < '2017-04-01'), 0) as spend_jan_mar,
        coalesce(sum(spend) filter (where month_start >= '2017-10-01'), 0) as spend_oct_dec
    from {{ ref('fct_household_month') }}
    group by 1
)

select
    household_id,
    '2017-12-31'::date as as_of_date,
    spend_year,
    spend_jan_mar,
    spend_oct_dec,
    spend_oct_dec - spend_jan_mar as spend_change,
    case
        when spend_jan_mar = 0 then 'No Jan-Mar spend'
        when spend_oct_dec = 0 then 'Stopped'
        when spend_oct_dec < {{ var('slipping_threshold') }} * spend_jan_mar then 'Slipping'
        when spend_oct_dec < spend_jan_mar then 'Down a little'
        else 'Steady or growing'
    end as status,
    spend_jan_mar > 0 as is_comparable,
    spend_jan_mar > 0
        and spend_oct_dec < {{ var('slipping_threshold') }} * spend_jan_mar as is_slipping
from spend
