{% macro fact_cleanup_before_insert() %}
    {%- if is_incremental()
           and not var('s03_fast_append', false)
           and not var('b01_use_mock', false)
           and not var('fact_full_reload', false) -%}
        {%- if var('source_file_name', none) is not none -%}
            {%- set fname = var('source_file_name') | replace("'", "''") -%}
            {%- set file_id_sql -%}
                SELECT file_id FROM meta.file_manifest WHERE file_name = '{{ fname }}'
            {%- endset -%}
        {%- elif var('source_file_names', none) is not none -%}
            {%- set fnames = [] -%}
            {%- for f in var('source_file_names') -%}
                {%- do fnames.append("'" ~ (f | replace("'", "''")) ~ "'") -%}
            {%- endfor -%}
            {%- set file_id_sql -%}
                SELECT file_id FROM meta.file_manifest WHERE file_name IN ({{ fnames | join(', ') }})
            {%- endset -%}
        {%- elif var('load_batch_id', none) is not none -%}
            {%- set bid = var('load_batch_id') | replace("'", "''") -%}
            {%- set file_id_sql -%}
                SELECT DISTINCT m.file_id
                FROM staging.raw_yellow_trips r
                JOIN meta.file_manifest m ON m.file_name = r.source_file_name
                WHERE r.load_batch_id = '{{ bid }}'
            {%- endset -%}
        {%- else -%}
            {%- set file_id_sql -%}
                SELECT DISTINCT m.file_id
                FROM staging.raw_yellow_trips r
                JOIN meta.file_manifest m ON m.file_name = r.source_file_name
            {%- endset -%}
        {%- endif -%}
        DO $$
        DECLARE
            v_rec record;
            v_lo bigint;
            v_hi bigint;
            v_has_rows boolean;
        BEGIN
            FOR v_rec IN
                SELECT
                    m.file_id,
                    CASE
                        WHEN m.file_name ~ '(19|20)[0-9]{2}[-_](0[1-9]|1[0-2])' THEN
                            regexp_replace(
                                substring(m.file_name from '((?:19|20)[0-9]{2}[-_](?:0[1-9]|1[0-2]))'),
                                '[-_]', '', 'g'
                            )::bigint
                        ELSE NULL::bigint
                    END AS ym_prefix
                FROM meta.file_manifest m
                WHERE m.file_id IN ({{ file_id_sql }})
            LOOP
                IF v_rec.ym_prefix IS NOT NULL THEN
                    v_lo := v_rec.ym_prefix * 1000000000::bigint;
                    v_hi := (v_rec.ym_prefix + 1) * 1000000000::bigint;
                    SELECT EXISTS (
                        SELECT 1 FROM {{ this }}
                        WHERE "TripKey" >= v_lo AND "TripKey" < v_hi
                          AND "SourceFileID" = v_rec.file_id
                    ) INTO v_has_rows;
                    IF v_has_rows THEN
                        DELETE FROM {{ this }}
                        WHERE "TripKey" >= v_lo AND "TripKey" < v_hi
                          AND "SourceFileID" = v_rec.file_id;
                    END IF;
                ELSE
                    SELECT EXISTS (
                        SELECT 1 FROM {{ this }} WHERE "SourceFileID" = v_rec.file_id
                    ) INTO v_has_rows;
                    IF v_has_rows THEN
                        DELETE FROM {{ this }} WHERE "SourceFileID" = v_rec.file_id;
                    END IF;
                END IF;
            END LOOP;
        END $$;
    {%- else -%}
        SELECT 1
    {%- endif -%}
{% endmacro %}
