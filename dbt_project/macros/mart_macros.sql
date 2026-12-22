{% macro mart_cleanup_before_insert(key_col, is_date_key=false) %}
    {%- if is_incremental() -%}
        {%- set mks = var('mart_month_keys', none) -%}
        {%- if mks is not none and (mks | length) > 0 -%}
            {%- if is_date_key -%}
                DELETE FROM {{ this }}
                WHERE {{ key_col }} IN (
                    SELECT "DateKey" FROM {{ ref('dim_date') }}
                    WHERE month_key IN ({{ mks | join(', ') }})
                )
            {%- else -%}
                DELETE FROM {{ this }}
                WHERE {{ key_col }} IN ({{ mks | join(', ') }})
            {%- endif -%}
        {%- else -%}
            TRUNCATE TABLE {{ this }}
        {%- endif -%}
    {%- else -%}
        SELECT 1
    {%- endif -%}
{% endmacro %}

{% macro mart_cleanup_dual_role_before_insert(key_col, is_date_key=false) %}
    {%- if is_incremental() -%}
        {%- set mks = var('mart_month_keys', none) -%}
        {%- if mks is not none and (mks | length) > 0 -%}
            {%- if is_date_key -%}
                DELETE FROM {{ this }}
                WHERE role = 'DROPOFF'
                   OR (
                       role = 'PICKUP'
                       AND {{ key_col }} IN (
                           SELECT "DateKey" FROM {{ ref('dim_date') }}
                           WHERE month_key IN ({{ mks | join(', ') }})
                       )
                   )
            {%- else -%}
                DELETE FROM {{ this }}
                WHERE role = 'DROPOFF'
                   OR (role = 'PICKUP' AND {{ key_col }} IN ({{ mks | join(', ') }}))
            {%- endif -%}
        {%- else -%}
            TRUNCATE TABLE {{ this }}
        {%- endif -%}
    {%- else -%}
        SELECT 1
    {%- endif -%}
{% endmacro %}
