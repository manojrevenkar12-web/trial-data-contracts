{#- SQL that differs between DuckDB (local, CI) and Snowflake (production). Models call these, never the dialect. -#}

{% macro parse_date(col) -%}
  {%- if target.type == 'snowflake' -%}
    {%- if var('lenient_dates', false) -%}
      coalesce(try_to_date({{ col }}, 'YYYY-MM-DD'), try_to_date({{ col }}, 'MM/DD/YYYY'))
    {%- else -%}
      try_to_date({{ col }}, 'YYYY-MM-DD')
    {%- endif -%}
  {%- else -%}
    {%- if var('lenient_dates', false) -%}
      cast(coalesce(try_strptime({{ col }}, '%Y-%m-%d'), try_strptime({{ col }}, '%m/%d/%Y')) as date)
    {%- else -%}
      cast(try_strptime({{ col }}, '%Y-%m-%d') as date)
    {%- endif -%}
  {%- endif -%}
{%- endmacro %}

{% macro days_between(start, end) -%}
  {%- if target.type == 'snowflake' -%}
    datediff(day, {{ start }}, {{ end }})
  {%- else -%}
    date_diff('day', {{ start }}, {{ end }})
  {%- endif -%}
{%- endmacro %}

{% macro as_of() -%}
  cast('{{ var("as_of") }}' as date)
{%- endmacro %}
