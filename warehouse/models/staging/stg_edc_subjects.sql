-- Participant status from the EDC. With dedup, the latest status per participant.
with src as (
    select
        STUDYID as study_id,
        SITEID as site_code,
        SUBJID as subject_id,
        DSDECOD as status,
        {{ parse_date('DSSTDTC') }} as status_date,
        BRTHDTC as birth,
        SEX as sex,
        COMMENT as comment,
        _loaded_day as loaded_day
    from {{ source('raw', 'raw_edc') }}
)
select *
from src
where status_date is not null
{% if var('dedup', true) %}
qualify row_number() over (
    partition by study_id, subject_id
    order by status_date desc, case when status = 'SCREENING' then 0 else 1 end desc, loaded_day desc
) = 1
{% endif %}
