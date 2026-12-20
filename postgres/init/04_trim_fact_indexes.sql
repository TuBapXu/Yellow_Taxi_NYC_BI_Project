-- ============================================================================
-- Migration lũy đẳng: Tinh gọn Index trên dds."FactTaxiTrip" (14 -> 3 indexes)
-- Giữ lại:
--   1. PRIMARY KEY ("TripKey")
--   2. idx_fact_pickup_date ("PickupDateKey")
--   3. idx_fact_pickup_zone ("PickupZoneKey")
-- Loại bỏ:
--   - uq_fact_source_lineage (trùng tính duy nhất 1-1 với TripKey MD5)
--   - 10 secondary B-Tree indexes ít dùng / cardinality thấp (tầng BI đọc qua mart)
-- An toàn khi chạy lặp nhiều lần trên DW_DB đã khởi tạo.
-- ============================================================================

ALTER TABLE dds."FactTaxiTrip" DROP CONSTRAINT IF EXISTS uq_fact_source_lineage;

DROP INDEX IF EXISTS dds.idx_fact_dropoff_date;
DROP INDEX IF EXISTS dds.idx_fact_pickup_time;
DROP INDEX IF EXISTS dds.idx_fact_dropoff_time;
DROP INDEX IF EXISTS dds.idx_fact_dropoff_zone;
DROP INDEX IF EXISTS dds.idx_fact_vendor;
DROP INDEX IF EXISTS dds.idx_fact_payment;
DROP INDEX IF EXISTS dds.idx_fact_ratecode;
DROP INDEX IF EXISTS dds.idx_fact_passenger_grp;
DROP INDEX IF EXISTS dds.idx_fact_distance_band;
DROP INDEX IF EXISTS dds.idx_fact_usable_flags;

-- Đảm bảo 2 secondary index thiết yếu luôn tồn tại
CREATE INDEX IF NOT EXISTS idx_fact_pickup_date ON dds."FactTaxiTrip" ("PickupDateKey");
CREATE INDEX IF NOT EXISTS idx_fact_pickup_zone ON dds."FactTaxiTrip" ("PickupZoneKey");

ANALYZE dds."FactTaxiTrip";
