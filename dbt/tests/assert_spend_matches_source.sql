-- Every model must add up to the source to the cent. Returns a row per model that doesn't.
with source_total as (
    select sum(sales_value) as total from {{ source('raw', 'purchases') }}
),

model_totals as (
    select 'fct_purchase_lines' as model, sum(spend) as total from {{ ref('fct_purchase_lines') }}
    union all
    select 'fct_baskets', sum(spend) from {{ ref('fct_baskets') }}
    union all
    select 'fct_household_month', sum(spend) from {{ ref('fct_household_month') }}
    union all
    select 'mart_household_status', sum(spend_year) from {{ ref('mart_household_status') }}
    union all
    select 'lines joined to products', sum(lines.spend)
    from {{ ref('fct_purchase_lines') }} as lines
    inner join {{ ref('dim_product') }} using (product_id)
)

select model, model_totals.total, source_total.total as source_total
from model_totals
cross join source_total
where model_totals.total is distinct from source_total.total
