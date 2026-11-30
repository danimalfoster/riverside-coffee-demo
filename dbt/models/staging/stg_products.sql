select
    product_id::int                 as product_id,
    trim(product_name)              as product_name,
    trim(category)                  as category,
    base_price::number(8, 2)        as base_price,
    unit_cost::number(8, 2)         as unit_cost,
    is_active::boolean              as is_active
from {{ source('raw', 'products') }}
