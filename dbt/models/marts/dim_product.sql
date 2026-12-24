select
    product_id,
    department,
    brand,
    product_category,
    product_type,
    package_size,
    true as is_in_product_table
from {{ ref('stg_products') }}

union all

-- Products that were bought but are missing from the product table. Kept, so no spend is lost.
select distinct
    purchases.product_id,
    'Unknown product',
    'Unknown',
    'Unknown',
    'Unknown',
    null,
    false
from {{ ref('stg_purchases') }} as purchases
left join {{ ref('stg_products') }} as products using (product_id)
where products.product_id is null
