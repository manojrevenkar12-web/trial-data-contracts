-- The AI-ready participant table: what an agent or a model may read. On the platform, participant keys are
-- pseudonymised, birth dates are years and free text is redacted before load.
select
    e.study_id,
    e.subject_id,
    k.site_key,
    d.country,
    e.status,
    e.status_date,
    e.birth,
    e.sex,
    e.comment
from {{ ref('stg_edc_subjects') }} as e
left join {{ ref('int_site_keys') }} as k
    on e.study_id = k.study_id and e.site_code = k.code
left join {{ ref('dim_site') }} as d
    on k.study_id = d.study_id and k.site_key = d.site_key
