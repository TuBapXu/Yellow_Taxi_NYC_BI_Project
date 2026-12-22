-- ============================================================================
-- Migration lũy đẳng: Tạo schema mart (pre-aggregation cho Power BI)
-- và đồng bộ định nghĩa TIP_RATE theo B03 MR01 (thêm FareAmount > 0).
-- An toàn khi chạy lặp nhiều lần trên DW_DB đã khởi tạo.
-- ============================================================================
BEGIN;

CREATE SCHEMA IF NOT EXISTS mart;

UPDATE meta.kpi_definition
SET filter_spec = '{"IsAmountUsable":true,"IsElectronicTipObservable":true,"FareAmount":{"gt":0}}'::jsonb
WHERE kpi_code = 'TIP_RATE' AND kpi_version = 'v1.0';

COMMIT;
