-- Known limit, reported and not hidden: these lines are kept as "Unknown product".
{{ config(severity='warn') }}
select lines.purchase_line_id
from {{ ref('fct_purchase_lines') }} as lines
inner join {{ ref('dim_product') }} as products using (product_id)
where not products.is_in_product_table
