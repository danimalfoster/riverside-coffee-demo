select
    location_id::int            as location_id,
    trim(location_name)         as location_name,
    trim(region)                as region,
    address,
    opened_date::date           as opened_date,
    has_drive_thru::boolean     as has_drive_thru,
    seats::int                  as seats
from {{ source('raw', 'locations') }}
