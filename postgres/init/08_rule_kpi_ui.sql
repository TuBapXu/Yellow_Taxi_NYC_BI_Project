-- ============================================================================
-- Migration lũy đẳng cho trang "DQ Rule & KPI" trên web (NBINH).
--   meta.rule_change_log   : nhật ký mỗi lần đổi rule hoặc KPI (ai đổi, đổi gì, áp dụng từ tháng nào, lý do)
--   meta.dq_stats_snapshot : số chuyến theo tổ hợp mã lỗi và năm của file, tính lại khi bấm "Tính lại số liệu"
--                            (kèm số chuyến vượt từng mức ngưỡng để xem trước khi đổi ngưỡng)
-- DB đã có dữ liệu thì chạy tay một lần:
--   docker exec -i lab-postgres psql -U postgres -d DW_DB < postgres/init/08_rule_kpi_ui.sql
-- ============================================================================

CREATE TABLE IF NOT EXISTS meta.rule_change_log (
    log_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    changed_at timestamptz NOT NULL DEFAULT now(),
    changed_by text NOT NULL CHECK (btrim(changed_by) <> ''),
    object_type varchar(8) NOT NULL CHECK (object_type IN ('rule', 'kpi')),
    object_code varchar(64) NOT NULL,
    version_from varchar(32),
    version_to varchar(32),
    effective_from date CHECK (effective_from IS NULL OR extract(day FROM effective_from) = 1),
    old_value jsonb NOT NULL DEFAULT '{}',
    new_value jsonb NOT NULL DEFAULT '{}',
    reason text NOT NULL CHECK (length(btrim(reason)) >= 5)
);
CREATE INDEX IF NOT EXISTS ix_rule_change_log_time ON meta.rule_change_log (changed_at DESC);
COMMENT ON TABLE meta.rule_change_log IS
    'Nhật ký thay đổi từ trang DQ Rule & KPI. Rule: version_from -> version_to, áp dụng cho file từ effective_from.';

CREATE TABLE IF NOT EXISTS meta.dq_stats_snapshot (
    snapshot_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    computed_at timestamptz NOT NULL DEFAULT now(),
    fact_rows bigint NOT NULL CHECK (fact_rows >= 0),
    combos jsonb NOT NULL CHECK (jsonb_typeof(combos) = 'array'),
    levels jsonb
);
ALTER TABLE meta.dq_stats_snapshot ADD COLUMN IF NOT EXISTS levels jsonb;  -- DB đã chạy bản đầu của file này
COMMENT ON COLUMN meta.dq_stats_snapshot.combos IS
    'Mảng [năm file, DataQualityFlags, AttributeQualityFlags, số chuyến]. Tổng số chuyến bằng fact_rows.';
COMMENT ON COLUMN meta.dq_stats_snapshot.levels IS
    'Số chuyến vượt từng mức ngưỡng theo năm file: {tham số: {levels: [...], years: {năm: [số chuyến]}}}.';

