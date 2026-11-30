with deduped as (
    select *
    from {{ source('raw', 'order_items') }}
    qualify row_number() over (partition by order_item_id order by _loaded_at desc) = 1
)

select
    order_item_id::int                          as order_item_id,
    order_id::int                               as order_id,
    product_id::int                             as product_id,
    quantity::int                               as quantity,
    unit_price::number(8, 2)                    as unit_price,
    discount_amount::number(8, 2)               as discount_amount,
    (quantity * unit_price)::number(10, 2)      as gross_amount,
    (quantity * unit_price - discount_amount)::number(10, 2) as net_amount,
    _loaded_at
from deduped
