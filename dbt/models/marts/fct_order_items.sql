{{
    config(
        materialized='incremental',
        unique_key='order_item_id',
        cluster_by=['order_date']
    )
}}

-- One row per item sold. Revenue on refunded orders is set to zero so totals match what
-- the business actually kept; the gross amount is still there for refund analysis.
select
    i.order_item_id,
    i.order_id,
    o.order_date,
    o.ordered_at,
    o.location_id,
    o.customer_id,
    i.product_id,
    o.channel,
    o.is_refunded,
    i.quantity,
    i.unit_price,
    i.gross_amount,
    i.discount_amount,
    iff(o.is_refunded, 0, i.net_amount)                         as net_revenue,
    iff(o.is_refunded, 0, i.quantity * p.unit_cost)::number(10, 2) as cost_of_goods,
    greatest(i._loaded_at, o._loaded_at)                        as _loaded_at
from {{ ref('stg_order_items') }} i
join {{ ref('stg_orders') }} o on o.order_id = i.order_id
join {{ ref('stg_products') }} p on p.product_id = i.product_id

{% if is_incremental() %}
where greatest(i._loaded_at, o._loaded_at) > (select max(_loaded_at) from {{ this }})
{% endif %}
