-- Every CTMS site snapshot row. PREV_SITEID is set when a site was renamed.
select
    STUDYID as study_id,
    SITEID as site_code,
    COUNTRY as country,
    SITESTAT as status,
    {{ parse_date('ACTDT') }} as activation_date,
    nullif(PREV_SITEID, '') as prev_site_code,
    _loaded_day as loaded_day
from {{ source('raw', 'raw_ctms') }}
