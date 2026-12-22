{#
  Hybrid Incremental Strategy cho dds."FactTaxiTrip" (Phương án 2):
    - Nhánh 1 (APPEND — tệp tháng mới chưa có dữ liệu trong Fact):
        Kiểm tra EXISTS qua dải khóa chính BIGINT [YYYYMM*10^9, (YYYYMM+1)*10^9) (~1 ms)
        -> chèn nối đuôi trực tiếp (INSERT), không JOIN so sánh, đạt tốc độ tối đa.
    - Nhánh 2 (ROW_MERGE — tệp cũ đổi SHA-256 hoặc phục hồi từ STAGED):
        Quét đúng dải PK của tệp đó (không đụng >100M dòng các tháng khác):
          2a. UPDATE chỉ những dòng có ít nhất 1 cột nghiệp vụ/FK/DQ thay đổi (IS DISTINCT FROM);
              dòng không đổi giữ nguyên hoàn toàn (giữ nguyên LoadBatchKey, 0 dead tuple).
          2b. INSERT chỉ những dòng mới chưa tồn tại TripKey.
          2c. DELETE chỉ những dòng thừa không còn trong tệp mới (hoặc chuyển sang quarantine).
#}

{% macro _fact_scoped_file_ids_sql() %}
    {%- if var('source_file_name', none) is not none -%}
        {%- set fname = var('source_file_name') | replace("'", "''") -%}
        SELECT file_id FROM meta.file_manifest WHERE file_name = '{{ fname }}'
    {%- elif var('source_file_names', none) is not none -%}
        {%- set fnames = [] -%}
        {%- for f in var('source_file_names') -%}
            {%- do fnames.append("'" ~ (f | replace("'", "''")) ~ "'") -%}
        {%- endfor -%}
        SELECT file_id FROM meta.file_manifest WHERE file_name IN ({{ fnames | join(', ') }})
    {%- elif var('load_batch_id', none) is not none -%}
        {%- set bid = var('load_batch_id') | replace("'", "''") -%}
        SELECT DISTINCT m.file_id
        FROM staging.raw_yellow_trips r
        JOIN meta.file_manifest m ON m.file_name = r.source_file_name
        WHERE r.load_batch_id = '{{ bid }}'
    {%- else -%}
        SELECT DISTINCT m.file_id
        FROM staging.raw_yellow_trips r
        JOIN meta.file_manifest m ON m.file_name = r.source_file_name
    {%- endif -%}
{% endmacro %}


{% macro get_incremental_fact_hybrid_merge_sql(arg_dict) %}
    {%- set target = arg_dict['target_relation'] -%}
    {%- set temp_relation = arg_dict['temp_relation'] -%}
    {%- set dest_columns = arg_dict['dest_columns'] -%}

    {%- set dest_cols_csv = get_quoted_csv(dest_columns | map(attribute='name')) -%}
    {%- set src_cols_list = [] -%}
    {%- for col in dest_columns -%}
        {%- do src_cols_list.append('s.' ~ adapter.quote(col.name)) -%}
    {%- endfor -%}
    {%- set src_cols_csv = src_cols_list | join(', ') -%}

    {%- set excluded_compare = ['TripKey', 'SourceRowNumber', 'SourceFileID', 'LoadBatchKey'] -%}
    {%- set compare_cols = [] -%}
    {%- for col in dest_columns -%}
        {%- if col.name not in excluded_compare -%}
            {%- do compare_cols.append(col.name) -%}
        {%- endif -%}
    {%- endfor -%}

    DO $$
    DECLARE
        v_rec record;
        v_lo bigint;
        v_hi bigint;
        v_has_existing boolean;
        v_temp_indexed boolean := false;
        v_src_cnt bigint := 0;
        v_upd bigint := 0;
        v_ins bigint := 0;
        v_del bigint := 0;
        v_unchanged bigint := 0;
    BEGIN
        CREATE TEMP TABLE IF NOT EXISTS _fact_hybrid_stats (
            file_name text,
            load_mode text,
            rows_inserted bigint,
            rows_updated bigint,
            rows_deleted bigint,
            rows_unchanged bigint
        ) ON COMMIT DROP;
        TRUNCATE TABLE _fact_hybrid_stats;

        -- Đóng hẳn cursor đọc temp_relation trước vòng lặp để cho phép CREATE INDEX khi vào nhánh ROW_MERGE
        CREATE TEMP TABLE IF NOT EXISTS _fact_hybrid_files (
            file_id int,
            file_name text,
            ym_prefix bigint
        ) ON COMMIT DROP;
        TRUNCATE TABLE _fact_hybrid_files;

        INSERT INTO _fact_hybrid_files (file_id, file_name, ym_prefix)
        SELECT DISTINCT
            m.file_id,
            m.file_name,
            CASE
                WHEN m.file_name ~ '(19|20)[0-9]{2}[-_](0[1-9]|1[0-2])' THEN
                    regexp_replace(
                        substring(m.file_name from '((?:19|20)[0-9]{2}[-_](?:0[1-9]|1[0-2]))'),
                        '[-_]', '', 'g'
                    )::bigint
                ELSE NULL::bigint
            END AS ym_prefix
        FROM (
            SELECT DISTINCT "SourceFileID" AS file_id FROM {{ temp_relation }}
            UNION
            SELECT file_id FROM meta.file_manifest WHERE file_id IN ({{ _fact_scoped_file_ids_sql() }})
        ) sf
        JOIN meta.file_manifest m ON m.file_id = sf.file_id;

        FOR v_rec IN
            SELECT file_id, file_name, ym_prefix
            FROM _fact_hybrid_files
            ORDER BY file_id
        LOOP
            IF v_rec.ym_prefix IS NOT NULL THEN
                v_lo := v_rec.ym_prefix * 1000000000::bigint;
                v_hi := (v_rec.ym_prefix + 1) * 1000000000::bigint;
                SELECT EXISTS (
                    SELECT 1 FROM {{ target }}
                    WHERE "TripKey" >= v_lo AND "TripKey" < v_hi
                      AND "SourceFileID" = v_rec.file_id
                ) INTO v_has_existing;
            ELSE
                SELECT EXISTS (
                    SELECT 1 FROM {{ target }}
                    WHERE "SourceFileID" = v_rec.file_id
                ) INTO v_has_existing;
            END IF;

            IF NOT v_has_existing THEN
                -- NHÁNH 1: APPEND nối đuôi trực tiếp cho tệp tháng mới
                INSERT INTO {{ target }} ({{ dest_cols_csv }})
                SELECT {{ dest_cols_csv }}
                FROM {{ temp_relation }}
                WHERE "SourceFileID" = v_rec.file_id;
                GET DIAGNOSTICS v_ins = ROW_COUNT;

                INSERT INTO _fact_hybrid_stats
                VALUES (v_rec.file_name, 'APPEND', v_ins, 0, 0, 0);
            ELSE
                -- NHÁNH 2: ROW-LEVEL MERGE cho tệp cũ có cập nhật / phục hồi
                IF NOT v_temp_indexed THEN
                    CREATE INDEX ON {{ temp_relation }} ("TripKey");
                    ANALYZE {{ temp_relation }};
                    v_temp_indexed := true;
                END IF;

                SELECT COUNT(*) INTO v_src_cnt
                FROM {{ temp_relation }}
                WHERE "SourceFileID" = v_rec.file_id;

                IF v_rec.ym_prefix IS NOT NULL THEN
                    -- 2a. UPDATE chỉ dòng có ít nhất 1 cột nghiệp vụ/FK/DQ thay đổi
                    UPDATE {{ target }} t
                    SET
                        {% for c in compare_cols -%}
                        {{ adapter.quote(c) }} = s.{{ adapter.quote(c) }},
                        {% endfor -%}
                        "LoadBatchKey" = s."LoadBatchKey"
                    FROM {{ temp_relation }} s
                    WHERE t."TripKey" = s."TripKey"
                      AND t."TripKey" >= v_lo AND t."TripKey" < v_hi
                      AND t."SourceFileID" = v_rec.file_id
                      AND s."SourceFileID" = v_rec.file_id
                      AND (
                          {% for c in compare_cols -%}
                          t.{{ adapter.quote(c) }}{% if not loop.last %}, {% endif %}
                          {% endfor %}
                      ) IS DISTINCT FROM (
                          {% for c in compare_cols -%}
                          s.{{ adapter.quote(c) }}{% if not loop.last %}, {% endif %}
                          {% endfor %}
                      );
                    GET DIAGNOSTICS v_upd = ROW_COUNT;

                    -- 2b. INSERT chỉ dòng mới chưa tồn tại TripKey
                    INSERT INTO {{ target }} ({{ dest_cols_csv }})
                    SELECT {{ src_cols_csv }}
                    FROM {{ temp_relation }} s
                    WHERE s."SourceFileID" = v_rec.file_id
                      AND NOT EXISTS (
                          SELECT 1 FROM {{ target }} t
                          WHERE t."TripKey" = s."TripKey"
                            AND t."TripKey" >= v_lo AND t."TripKey" < v_hi
                            AND t."SourceFileID" = v_rec.file_id
                      );
                    GET DIAGNOSTICS v_ins = ROW_COUNT;

                    -- 2c. DELETE chỉ dòng thừa không còn trong tệp mới
                    DELETE FROM {{ target }} t
                    WHERE t."TripKey" >= v_lo AND t."TripKey" < v_hi
                      AND t."SourceFileID" = v_rec.file_id
                      AND NOT EXISTS (
                          SELECT 1 FROM {{ temp_relation }} s
                          WHERE s."TripKey" = t."TripKey"
                            AND s."SourceFileID" = v_rec.file_id
                      );
                    GET DIAGNOSTICS v_del = ROW_COUNT;
                ELSE
                    -- Fallback không giới hạn dải năm-tháng cho tệp mock không mang nhãn YYYY-MM
                    UPDATE {{ target }} t
                    SET
                        {% for c in compare_cols -%}
                        {{ adapter.quote(c) }} = s.{{ adapter.quote(c) }},
                        {% endfor -%}
                        "LoadBatchKey" = s."LoadBatchKey"
                    FROM {{ temp_relation }} s
                    WHERE t."TripKey" = s."TripKey"
                      AND t."SourceFileID" = v_rec.file_id
                      AND s."SourceFileID" = v_rec.file_id
                      AND (
                          {% for c in compare_cols -%}
                          t.{{ adapter.quote(c) }}{% if not loop.last %}, {% endif %}
                          {% endfor %}
                      ) IS DISTINCT FROM (
                          {% for c in compare_cols -%}
                          s.{{ adapter.quote(c) }}{% if not loop.last %}, {% endif %}
                          {% endfor %}
                      );
                    GET DIAGNOSTICS v_upd = ROW_COUNT;

                    INSERT INTO {{ target }} ({{ dest_cols_csv }})
                    SELECT {{ src_cols_csv }}
                    FROM {{ temp_relation }} s
                    WHERE s."SourceFileID" = v_rec.file_id
                      AND NOT EXISTS (
                          SELECT 1 FROM {{ target }} t
                          WHERE t."TripKey" = s."TripKey"
                            AND t."SourceFileID" = v_rec.file_id
                      );
                    GET DIAGNOSTICS v_ins = ROW_COUNT;

                    DELETE FROM {{ target }} t
                    WHERE t."SourceFileID" = v_rec.file_id
                      AND NOT EXISTS (
                          SELECT 1 FROM {{ temp_relation }} s
                          WHERE s."TripKey" = t."TripKey"
                            AND s."SourceFileID" = v_rec.file_id
                      );
                    GET DIAGNOSTICS v_del = ROW_COUNT;
                END IF;

                v_unchanged := GREATEST(v_src_cnt - v_upd - v_ins, 0);
                INSERT INTO _fact_hybrid_stats
                VALUES (v_rec.file_name, 'ROW_MERGE', v_ins, v_upd, v_del, v_unchanged);
            END IF;
        END LOOP;
    END $$;
{% endmacro %}


{% macro log_fact_hybrid_stats() %}
    {%- if execute
           and is_incremental()
           and not var('s03_fast_append', false)
           and not var('b01_use_mock', false)
           and not var('fact_full_reload', false) -%}
        {%- set check = run_query("SELECT to_regclass('pg_temp._fact_hybrid_stats') IS NOT NULL AS ok") -%}
        {%- if check and check.rows and check.rows[0][0] -%}
            {%- set stats = run_query("SELECT file_name, load_mode, rows_inserted, rows_updated, rows_deleted, rows_unchanged FROM _fact_hybrid_stats ORDER BY file_name") -%}
            {%- for row in stats.rows -%}
                {%- do log("[HYBRID-FACT] file=" ~ row[0] ~ " | mode=" ~ row[1] ~ " | inserted=" ~ row[2] ~ " | updated=" ~ row[3] ~ " | deleted=" ~ row[4] ~ " | unchanged=" ~ row[5], info=True) -%}
            {%- endfor -%}
        {%- endif -%}
    {%- endif -%}
    SELECT 1
{% endmacro %}
