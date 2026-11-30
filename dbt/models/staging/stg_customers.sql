select
    customer_id::int            as customer_id,
    first_name,
    last_name,
    lower(email)                as email,
    signup_date::date           as signup_date,
    home_location_id::int       as home_location_id,
    loyalty_tier
from {{ source('raw', 'customers') }}
