-- Screen-failure rate per study among participants with a screening decision.
select
    study_id,
    sum(case when status = 'SCREEN FAILURE' then 1 else 0 end) as screen_failures,
    sum(case when status in ('RANDOMIZED', 'SCREEN FAILURE') then 1 else 0 end) as decided,
    cast(sum(case when status = 'SCREEN FAILURE' then 1 else 0 end) as double)
        / nullif(sum(case when status in ('RANDOMIZED', 'SCREEN FAILURE') then 1 else 0 end), 0) as screen_fail_rate
from {{ ref('stg_edc_subjects') }}
group by study_id
