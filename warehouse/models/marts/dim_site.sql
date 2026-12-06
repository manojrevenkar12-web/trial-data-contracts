-- One row per site, under its stable key, with its latest attributes.
select
    s.study_id,
    k.site_key,
    s.site_code as current_code,
    s.country,
    s.status,
    s.activation_date
from {{ ref('stg_ctms_sites') }} as s
inner join {{ ref('int_site_keys') }} as k
    on s.study_id = k.study_id and s.site_code = k.code
qualify row_number() over (partition by s.study_id, k.site_key order by s.loaded_day desc) = 1
