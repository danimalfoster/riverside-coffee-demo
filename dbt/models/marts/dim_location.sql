select
    location_id,
    location_name,
    region,
    opened_date,
    has_drive_thru,
    seats
from {{ ref('stg_locations') }}
