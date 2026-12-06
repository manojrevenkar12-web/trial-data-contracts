-- One row per randomised participant. The IRT is the system of record for counts.
-- With dedup, a re-sent record replaces the earlier one instead of counting twice.
with src as (
    select
        STUDYID as study_id,
        SITEID as site_code,
        SUBJID as subject_id,
        {{ parse_date('RANDDT') }} as rand_date,
        ARM as arm,
        _file as source_file,
        _loaded_day as loaded_day
    from {{ source('raw', 'raw_irt') }}
)
select *
from src
where rand_date is not null
  and rand_date <= {{ as_of() }}
{% if var('dedup', true) %}
qualify row_number() over (partition by study_id, subject_id order by loaded_day desc, source_file desc) = 1
{% endif %}
