-- Daily totals by store. This is the table most reports and the chatbot start from,
-- because it is small and already summed.
select
    order_date,
    location_id,
    count(*)                                        as order_count,
    count_if(not is_refunded)                       as completed_orders,
    count_if(is_refunded)                           as refunded_orders,
    count_if(is_loyalty_member)                     as loyalty_orders,
    sum(item_count)                                 as items_sold,
    sum(net_revenue)                                as net_revenue,
    sum(gross_profit)                               as gross_profit,
    div0(sum(net_revenue), count_if(not is_refunded)) as average_ticket
from {{ ref('fct_orders') }}
group by order_date, location_id
