-- Written with dbt's own date macro and plain date arithmetic, so it runs the same on PostgreSQL and Snowflake.
with days as (
    select cast(date_day as date) as date_day
    from ({{ dbt.date_spine('day', "cast('2017-01-01' as date)", "cast('2018-01-01' as date)") }}) as spine
),

numbered as (
    select
        date_day,
        mod(date_day - cast('2016-12-26' as date), 7) + 1 as weekday_number  -- 26 December 2016 was a Monday
    from days
)

select
    date_day,
    cast(date_trunc('month', date_day) as date) as month_start,
    cast(extract(quarter from date_day) as int) as quarter,
    weekday_number,
    case weekday_number
        when 1 then 'Monday' when 2 then 'Tuesday' when 3 then 'Wednesday' when 4 then 'Thursday'
        when 5 then 'Friday' when 6 then 'Saturday' when 7 then 'Sunday'
    end as weekday_name
from numbered
