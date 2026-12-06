-- Maps every site code ever used to one stable site key.
{% if var('site_map', true) %}
-- Platform: through CTMS history, so records sent under an old code still find their site after a rename.
with codes as (
    select study_id, site_code as code, coalesce(prev_site_code, site_code) as site_key
    from {{ ref('stg_ctms_sites') }}
    union all
    select study_id, prev_site_code as code, prev_site_code as site_key
    from {{ ref('stg_ctms_sites') }}
    where prev_site_code is not null
)
select distinct study_id, code, site_key
from codes
{% else %}
-- Today: the latest snapshot per country is the site list, and a code is its own key.
select distinct study_id, site_code as code, site_code as site_key
from {{ ref('stg_ctms_sites') }}
qualify loaded_day = max(loaded_day) over (partition by country)
{% endif %}
