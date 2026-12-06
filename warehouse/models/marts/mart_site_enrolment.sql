-- Per site: randomised to date, in the recent window, and the last randomisation date.
select
    d.study_id,
    d.site_key,
    d.current_code,
    d.country,
    d.status,
    d.activation_date,
    count(f.subject_id) as randomised,
    sum(case when {{ days_between('f.rand_date', as_of()) }} < {{ var('recent_window_days') }} then 1 else 0 end)
        as recent,
    max(f.rand_date) as last_rand_date
from {{ ref('dim_site') }} as d
left join {{ ref('fct_randomisations') }} as f
    on d.study_id = f.study_id and d.site_key = f.site_key
group by d.study_id, d.site_key, d.current_code, d.country, d.status, d.activation_date
