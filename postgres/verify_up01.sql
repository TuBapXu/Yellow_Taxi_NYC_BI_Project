-- UP01 | Read-only checks. Run after 02_metadata_upgrade.sql.
BEGIN READ ONLY;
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
