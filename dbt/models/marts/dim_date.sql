with days as (
    select dateadd(day, seq4(), '2025-01-01'::date) as date_day
    from table(generator(rowcount => 1461))  -- 2025 through 2028
)

select
    date_day,
    year(date_day)                          as year,
    quarter(date_day)                       as quarter,
    month(date_day)                         as month,
    monthname(date_day)                     as month_name,
    date_trunc(month, date_day)::date       as month_start,
    date_trunc(week, date_day)::date        as week_start,
    dayofweekiso(date_day)                  as day_of_week,
    dayname(date_day)                       as day_name,
    dayofweekiso(date_day) in (6, 7)        as is_weekend
from days
