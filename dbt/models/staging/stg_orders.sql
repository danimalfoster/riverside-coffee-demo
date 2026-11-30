-- The same order can arrive more than once if a file is reloaded or an order is updated
-- (a refund, for example). Keep the latest version of each order.
with ranked as (
    select
        *,
        row_number() over (partition by order_id order by updated_at desc, _loaded_at desc) as version_rank
    from {{ source('raw', 'orders') }}
)

select
    order_id::int                       as order_id,
    location_id::int                    as location_id,
    nullif(customer_id, '')::int        as customer_id,
    ordered_at::timestamp_ntz           as ordered_at,
    ordered_at::date                    as order_date,
    channel,
    payment_method,
    status,
    status = 'refunded'                 as is_refunded,
    updated_at::timestamp_ntz           as updated_at,
    _loaded_at
from ranked
where version_rank = 1
