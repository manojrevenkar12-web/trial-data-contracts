{{ config(materialized='incremental', unique_key=['study_id', 'subject_id'], incremental_strategy='merge') }}
-- One row per randomised participant with its stable site. A record whose site code has no site is dropped by
-- the join; the orphan check in the pipeline counts those.
select
    r.study_id,
    r.subject_id,
    d.site_key,
    d.country,
    r.rand_date,
    r.arm,
    r.loaded_day
from {{ ref('stg_irt_randomisations') }} as r
inner join {{ ref('int_site_keys') }} as k
    on r.study_id = k.study_id and r.site_code = k.code
inner join {{ ref('dim_site') }} as d
    on k.study_id = d.study_id and k.site_key = d.site_key
{% if is_incremental() %}
where r.loaded_day > (select max(loaded_day) from {{ this }})
{% endif %}
