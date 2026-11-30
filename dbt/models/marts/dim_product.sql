select
    product_id,
    product_name,
    category,
    base_price,
    unit_cost,
    is_active
from {{ ref('stg_products') }}
