select
    day::date as date_day,
    date_trunc('month', day)::date as month_start,
    extract(quarter from day)::int as quarter,
    extract(isodow from day)::int as weekday_number,
    trim(to_char(day, 'Day')) as weekday_name
from generate_series('2017-01-01'::date, '2017-12-31'::date, interval '1 day') as day
