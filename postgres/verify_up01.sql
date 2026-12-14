-- UP01 | Read-only checks. Run after 02_metadata_upgrade.sql.
BEGIN READ ONLY;
-- Validate the UP01 -> UP02 handoff on the installed database, including older
-- installs. Counting the entire catalog can hide a gap or an inactive rule.
DO $handoff$
DECLARE
    month_start date;
    missing text;
    invalid text;
    versions integer;
    tested integer := 0;
BEGIN
    FOR month_start IN
        SELECT m::date FROM generate_series(DATE '2021-01-01', DATE '2024-01-01', interval '1 month') m
        UNION
        SELECT (substring(file_name FROM 17 FOR 7) || '-01')::date
        FROM meta.file_manifest
        WHERE file_name ~ '^yellow_tripdata_[0-9]{4}-(0[1-9]|1[0-2])[.]parquet$'
        ORDER BY 1
    LOOP
        WITH required(grp, codes) AS (VALUES
            ('time', ARRAY['MISSING_TIME','DATE_OUT_OF_DOMAIN','TIME_REVERSED','DURATION_OVER_24H']),
            ('distance', ARRAY['MISSING_DISTANCE','NEGATIVE_DISTANCE','ZERO_DISTANCE','DISTANCE_OUTLIER']),
            ('amount', ARRAY['MISSING_TOTAL_AMOUNT','MISSING_FARE_AMOUNT','MISSING_TIP_AMOUNT',
                'NEGATIVE_TOTAL_AMOUNT','ZERO_TOTAL_AMOUNT','NEGATIVE_FARE','NEGATIVE_TIP',
                'AMOUNT_OVER_5000','INCONSISTENT_TOTAL']),
            ('attribute', ARRAY['MISSING_PASSENGER_COUNT','INVALID_PASSENGER_COUNT','MISSING_VENDOR',
                'UNMAPPED_VENDOR','MISSING_RATE_CODE','UNMAPPED_RATE_CODE','MISSING_STORE_AND_FWD_FLAG',
                'INVALID_STORE_AND_FWD_FLAG','MONEY_ROUNDED'])
        ), expected AS (SELECT grp, unnest(codes) AS code FROM required)
        SELECT string_agg(e.code, ', ' ORDER BY e.code) FILTER (WHERE d.rule_code IS NULL),
               count(DISTINCT d.rule_version)
        INTO missing, versions
        FROM expected e
        LEFT JOIN meta.dq_rule_config d
            ON d.rule_code = e.code AND d.rule_group = e.grp AND d.is_active
           AND daterange(d.effective_from,d.effective_to,'[)') @> month_start;
        IF missing IS NOT NULL THEN
            RAISE EXCEPTION 'UP01 missing or misclassified rules for %: %', month_start, missing;
        END IF;
        IF versions <> 1 THEN
            RAISE EXCEPTION 'UP01 mixed rule versions for %: expected one QualityRuleVersion per file', month_start;
        END IF;

        SELECT string_agg(rule_code, ', ' ORDER BY rule_code) INTO invalid
        FROM meta.dq_rule_config
        WHERE is_active AND daterange(effective_from,effective_to,'[)') @> month_start
          AND (NOT meta.up01_valid_params(rule_code,params) OR CASE rule_code
            WHEN 'MONEY_ROUNDED' THEN
                jsonb_typeof(params->'decimal_places') IS DISTINCT FROM 'number'
                OR (params->>'decimal_places') !~ '^[0-9]+$'
            WHEN 'INVALID_STORE_AND_FWD_FLAG' THEN CASE
                WHEN jsonb_typeof(params->'allowed') IS DISTINCT FROM 'array' THEN true
                ELSE jsonb_array_length(params->'allowed') = 0 OR EXISTS (
                    SELECT FROM jsonb_array_elements(params->'allowed') a(v)
                    WHERE jsonb_typeof(a.v) <> 'string' OR btrim(a.v #>> '{}') = ''
                ) END
            ELSE false END);
        IF invalid IS NOT NULL THEN
            RAISE EXCEPTION 'UP01 invalid parameters for %: %', month_start, invalid;
        END IF;
        PERFORM * FROM meta.dq_date_window(month_start);
        tested := tested + 1;
    END LOOP;
    RAISE NOTICE 'UP01 verified 26 required rules, groups and parameters for % source months', tested;
END
$handoff$;
SELECT current_database() AS db, current_setting('server_version') AS server;
SELECT pipeline_name,lset,cet,active_run_id,last_success_run_id
FROM meta.etl_watermark ORDER BY 1;
SELECT rule_group, count(*) AS rules FROM meta.dq_rule_config
WHERE rule_version = 'v1.2' AND effective_from = '2021-01-01' GROUP BY 1 ORDER BY 1;
SELECT m.file_month, w.*
FROM (VALUES (DATE '2023-12-01'), (DATE '2024-01-01'), (DATE '2024-02-01')) AS m(file_month)
CROSS JOIN LATERAL meta.dq_date_window(m.file_month) AS w;
SELECT kpi_code, unit, warning_operator, warning_value FROM meta.kpi_definition
WHERE kpi_version='v1.0' ORDER BY 1;
SELECT pipeline_name,run_id,block_uuid,status,details FROM meta.pipeline_step_run
WHERE pipeline_name='metadata_upgrade' AND run_id='UP01-v1';
SELECT load_status, count(*) AS files, sum(total_rows) AS footer_rows,
       sum(staged_rows) AS raw_rows, sum(fact_rows) AS declared_fact_rows,
       sum(quarantine_rows) AS quarantine_rows
FROM meta.file_manifest GROUP BY 1 ORDER BY 1;

-- An advisory report only. Legacy loader SUCCESS is not proof of publication.
SELECT file_name,load_status,total_rows,staged_rows,fact_rows,quarantine_rows
FROM meta.file_manifest
WHERE load_status IN ('SUCCESS','COMPLETED_WITH_QUARANTINE')
  AND (total_rows IS NULL OR staged_rows IS DISTINCT FROM total_rows
       OR (fact_rows + quarantine_rows) IS DISTINCT FROM total_rows)
ORDER BY file_name;
COMMIT;
