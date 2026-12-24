-- A bad join can add or drop lines while leaving a plausible total.
select *
from (
    select
        (select count(*) from {{ source('raw', 'purchases') }}) as source_lines,
        (select count(*) from {{ ref('fct_purchase_lines') }}) as model_lines
) as counts
where source_lines <> model_lines
