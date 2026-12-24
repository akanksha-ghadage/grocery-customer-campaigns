-- Calendar used by the metric definitions.
select date_day from {{ ref('dim_date') }}
