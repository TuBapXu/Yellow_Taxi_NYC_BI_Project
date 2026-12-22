-- ============================================================================
-- TASK S02 (STINH): MACRO CHUYỂN ĐỔI HỆ TỌA ĐỘ POSTGIS & BẢO TOÀN FK DDS
-- ============================================================================

{% macro st_transform_multipolygon(geom_col, target_srid=4326, source_srid=2263) %}
    CASE
        WHEN {{ geom_col }} IS NULL THEN NULL
        WHEN ST_SRID({{ geom_col }}) = {{ target_srid }} THEN ST_Multi(ST_MakeValid({{ geom_col }}))::geometry(MultiPolygon, {{ target_srid }})
        WHEN ST_SRID({{ geom_col }}) = 0 THEN ST_Multi(ST_MakeValid(ST_Transform(ST_SetSRID({{ geom_col }}, {{ source_srid }}), {{ target_srid }})))::geometry(MultiPolygon, {{ target_srid }})
        ELSE ST_Multi(ST_MakeValid(ST_Transform({{ geom_col }}, {{ target_srid }})))::geometry(MultiPolygon, {{ target_srid }})
    END
{% endmacro %}

{% macro ensure_dim_pk(pk_col) %}
    DO $$
    BEGIN
        IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conrelid = '{{ this }}'::regclass AND contype = 'p'
        ) THEN
            ALTER TABLE {{ this }} ADD PRIMARY KEY ("{{ pk_col }}");
        END IF;
    END $$;
{% endmacro %}

{% macro restore_fact_fk(fk_name, fact_col, dim_table, dim_pk) %}
    DO $$
    BEGIN
        IF to_regclass('dds."FactTaxiTrip"') IS NOT NULL
           AND NOT EXISTS (
               SELECT 1
               FROM pg_constraint c
               JOIN pg_attribute a
                 ON a.attrelid = c.conrelid AND a.attnum = ANY(c.conkey)
               WHERE c.conrelid = 'dds."FactTaxiTrip"'::regclass
                 AND c.contype = 'f'
                 AND c.confrelid = 'dds."{{ dim_table }}"'::regclass
                 AND a.attname = '{{ fact_col }}'
                 AND c.convalidated
           )
        THEN
            EXECUTE format('ALTER TABLE dds."FactTaxiTrip" DROP CONSTRAINT IF EXISTS %I', '{{ fk_name }}');
            EXECUTE format(
                'ALTER TABLE dds."FactTaxiTrip" ADD CONSTRAINT %I FOREIGN KEY (%I) REFERENCES dds."{{ dim_table }}" (%I)',
                '{{ fk_name }}', '{{ fact_col }}', '{{ dim_pk }}'
            );
        END IF;
    END $$;
{% endmacro %}