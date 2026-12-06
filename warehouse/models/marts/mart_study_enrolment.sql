-- Per study and country: the governed enrolment numbers the agent and the question service read.
select
    f.study_id,
    f.country,
    count(*) as randomised,
    sum(case when {{ days_between('f.rand_date', as_of()) }} < {{ var('recent_window_days') }} then 1 else 0 end)
        as recent,
    max(f.rand_date) as last_rand_date
from {{ ref('fct_randomisations') }} as f
group by f.study_id, f.country
