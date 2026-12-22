{# The dataset stores dates as YYMMDD. All dates are 19xx, so the century is fixed. #}
{% macro yymmdd_to_date(col) -%}
    make_date(1900 + cast(substr({{ col }}, 1, 2) as int),
              cast(substr({{ col }}, 3, 2) as int),
              cast(substr({{ col }}, 5, 2) as int))
{%- endmacro %}

{# Empty strings and single spaces in the raw files mean "missing". #}
{% macro clean(col) -%}
    nullif(trim({{ col }}), '')
{%- endmacro %}
