select
    product_id,
    manufacturer_id,
    department,
    brand,
    coalesce(product_category, 'Unknown') as product_category,
    coalesce(product_type, 'Unknown') as product_type,
    package_size
from {{ source('raw', 'products') }}
