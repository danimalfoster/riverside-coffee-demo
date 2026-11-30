-- Names and emails stay out of the marts. Analysts and the chatbot don't need them,
-- so the reporting layer only has the customer id and non-identifying attributes.
select
    customer_id,
    signup_date,
    home_location_id,
    loyalty_tier
from {{ ref('stg_customers') }}
