-- Daily revenue in the summary table must match the line-item detail to the penny.
-- Returns the days that don't match, so an empty result means the test passed.
with summary as (
    select order_date, sum(net_revenue) as revenue
    from {{ ref('agg_daily_location_sales') }}
    group by order_date
),

detail as (
    select order_date, sum(net_revenue) as revenue
    from {{ ref('fct_order_items') }}
    group by order_date
)

select s.order_date, s.revenue as summary_revenue, d.revenue as detail_revenue
from summary s
full outer join detail d on d.order_date = s.order_date
where abs(coalesce(s.revenue, 0) - coalesce(d.revenue, 0)) > 0.005
