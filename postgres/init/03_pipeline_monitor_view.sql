-- ============================================================================
-- UP03 | PostgreSQL 16. Run after 01_init.sql and 02_metadata_upgrade.sql.
-- Creates read-only monitoring views in schema meta:
--   1. meta.v_pipeline_monitor     : per-block and per-file execution view
--   2. meta.v_pipeline_run_summary : run-level rollup across latest attempts
-- Idempotent and safe on existing warehouses (zero data mutations).
-- ============================================================================
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL TIME ZONE 'UTC';

DO $check$
BEGIN
    IF to_regclass('meta.pipeline_step_run') IS NULL
       OR to_regclass('meta.etl_watermark') IS NULL
       OR to_regclass('meta.file_manifest') IS NULL THEN
        RAISE EXCEPTION 'Run 01_init.sql and 02_metadata_upgrade.sql before 03_pipeline_monitor_view.sql';
    END IF;
END
$check$;

CREATE OR REPLACE VIEW meta.v_pipeline_monitor AS
SELECT
    s.step_run_id,
    s.pipeline_name,
    s.run_id,
    s.block_uuid,
    CASE WHEN s.file_id IS NULL THEN 'BLOCK' ELSE 'FILE' END AS scope_type,
    s.attempt_no,
    s.status,
    fm.file_name,
    fm.source_schema_version,
    fm.load_status AS manifest_status,
    s.batch_id,
    s.started_at,
    s.finished_at,
    ROUND(
        EXTRACT(EPOCH FROM (COALESCE(s.finished_at, clock_timestamp()) - s.started_at))::numeric,
        2
    ) AS duration_seconds,
    s.rows_in,
    s.rows_out,
    s.quarantine_rows,
    CASE
        WHEN s.rows_out IS NOT NULL
         AND s.rows_out > 0
         AND EXTRACT(EPOCH FROM (COALESCE(s.finished_at, clock_timestamp()) - s.started_at)) > 0
        THEN ROUND(
            (s.rows_out / EXTRACT(EPOCH FROM (COALESCE(s.finished_at, clock_timestamp()) - s.started_at)))::numeric,
            1
        )
        ELSE NULL
    END AS throughput_rows_per_sec,
    s.error_message,
    s.details,
    w.lset AS pipeline_lset,
    w.cet AS pipeline_cet,
    w.active_run_id AS pipeline_active_run_id
FROM meta.pipeline_step_run s
LEFT JOIN meta.file_manifest fm ON fm.file_id = s.file_id
LEFT JOIN meta.etl_watermark w ON w.pipeline_name = s.pipeline_name
ORDER BY s.started_at, s.step_run_id;

COMMENT ON VIEW meta.v_pipeline_monitor IS
    'UP03: Theo doi truc quan trang thai, thoi gian, so dong va thong luong tung block/file tren CSDL.';

CREATE OR REPLACE VIEW meta.v_pipeline_run_summary AS
WITH latest_attempts AS (
    SELECT DISTINCT ON (pipeline_name, run_id, block_uuid, COALESCE(file_id, -1))
        pipeline_name,
        run_id,
        block_uuid,
        file_id,
        attempt_no,
        status,
        started_at,
        finished_at,
        rows_in,
        rows_out,
        quarantine_rows
    FROM meta.pipeline_step_run
    ORDER BY pipeline_name, run_id, block_uuid, COALESCE(file_id, -1), attempt_no DESC
),
run_bounds AS (
    SELECT
        pipeline_name,
        run_id,
        COUNT(*) AS total_attempts,
        MIN(started_at) AS started_at,
        CASE
            WHEN BOOL_OR(status = 'RUNNING') THEN NULL
            ELSE MAX(finished_at)
        END AS finished_at
    FROM meta.pipeline_step_run
    GROUP BY pipeline_name, run_id
)
SELECT
    la.pipeline_name,
    la.run_id,
    CASE
        WHEN BOOL_OR(la.status = 'RUNNING') THEN 'RUNNING'
        WHEN BOOL_OR(la.status = 'FAILED') THEN 'FAILED'
        WHEN BOOL_AND(la.status = 'SKIPPED') THEN 'SKIPPED'
        ELSE 'SUCCESS'
    END AS run_status,
    COUNT(*) FILTER (WHERE la.file_id IS NULL) AS block_steps,
    COUNT(*) FILTER (WHERE la.file_id IS NOT NULL) AS file_steps,
    COUNT(*) FILTER (WHERE la.status = 'SUCCESS') AS success_steps,
    COUNT(*) FILTER (WHERE la.status = 'SKIPPED') AS skipped_steps,
    COUNT(*) FILTER (WHERE la.status = 'FAILED') AS failed_steps,
    COUNT(*) FILTER (WHERE la.status = 'RUNNING') AS running_steps,
    rb.total_attempts,
    COALESCE(
        SUM(la.rows_in) FILTER (WHERE la.file_id IS NOT NULL),
        MAX(la.rows_in) FILTER (WHERE la.block_uuid = 'backfill_handover_gate'),
        MAX(la.rows_in) FILTER (WHERE la.file_id IS NULL),
        0
    ) AS total_rows_in,
    COALESCE(
        SUM(la.rows_out) FILTER (WHERE la.file_id IS NOT NULL),
        MAX(la.rows_out) FILTER (WHERE la.block_uuid = 'backfill_handover_gate'),
        MAX(la.rows_out) FILTER (WHERE la.file_id IS NULL),
        0
    ) AS total_rows_out,
    COALESCE(
        SUM(la.quarantine_rows) FILTER (WHERE la.file_id IS NOT NULL),
        MAX(la.quarantine_rows) FILTER (WHERE la.block_uuid = 'backfill_handover_gate'),
        MAX(la.quarantine_rows) FILTER (WHERE la.file_id IS NULL),
        0
    ) AS total_quarantine_rows,
    rb.started_at,
    rb.finished_at,
    ROUND(
        EXTRACT(EPOCH FROM (COALESCE(rb.finished_at, clock_timestamp()) - rb.started_at))::numeric,
        2
    ) AS total_duration_seconds,
    w.lset AS pipeline_lset,
    w.cet AS pipeline_cet,
    (w.active_run_id = la.run_id) AS is_active_run
FROM latest_attempts la
JOIN run_bounds rb
  ON rb.pipeline_name = la.pipeline_name
 AND rb.run_id = la.run_id
LEFT JOIN meta.etl_watermark w
  ON w.pipeline_name = la.pipeline_name
GROUP BY la.pipeline_name, la.run_id, rb.total_attempts, rb.started_at, rb.finished_at,
         w.lset, w.cet, w.active_run_id
ORDER BY rb.started_at DESC;

COMMENT ON VIEW meta.v_pipeline_run_summary IS
    'UP03: Tong hop tien do tung phien chay (run_id) dua tren lan thu moi nhat cua tung block/file.';

COMMIT;
