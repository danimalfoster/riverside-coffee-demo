{{
    config(
        materialized='incremental',
        unique_key='order_id',
        cluster_by=['order_date']
    )
}}

-- One row per order (ticket).
with items as (
    select
        order_id,
        sum(quantity)           as item_count,
        sum(gross_amount)       as gross_amount,
        sum(discount_amount)    as discount_amount,
        sum(net_revenue)        as net_revenue,
        sum(cost_of_goods)      as cost_of_goods,
        max(_loaded_at)         as _loaded_at
    from {{ ref('fct_order_items') }}
    {% if is_incremental() %}
    where _loaded_at > (select max(_loaded_at) from {{ this }})
    {% endif %}
    group by order_id
)

select
    o.order_id,
    o.order_date,
    o.ordered_at,
    hour(o.ordered_at)              as order_hour,
    o.location_id,
    o.customer_id,
    o.customer_id is not null       as is_loyalty_member,
    o.channel,
    o.payment_method,
    o.is_refunded,
    i.item_count,
    i.gross_amount,
    i.discount_amount,
    i.net_revenue,
    i.cost_of_goods,
    i.net_revenue - i.cost_of_goods as gross_profit,
    i._loaded_at
from items i
join {{ ref('stg_orders') }} o on o.order_id = i.order_id
