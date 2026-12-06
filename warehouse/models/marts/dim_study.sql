-- The protocol in force per study: target enrolment and planned last-participant-in day.
select
    STUDYID as study_id,
    cast(TARGET_N as integer) as target_n,
    cast(LPI_DAY as integer) as lpi_day,
    cast(MIN_AGE as integer) as min_age,
    cast(VERSION as integer) as protocol_version,
    SOURCE as source
from {{ source('raw', 'protocol_in_force') }}
