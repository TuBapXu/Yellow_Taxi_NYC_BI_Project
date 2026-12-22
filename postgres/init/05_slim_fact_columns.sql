-- ============================================================================
-- Migration lũy đẳng v1.2 -> v1.3: Tinh gọn bảng dds."FactTaxiTrip" (40 -> 33 cột, 14 -> 3 index)
--   - Thêm batch_key SERIAL UNIQUE và quality_rule_version VARCHAR(32) vào meta.batch_log
--   - Cập nhật 6/10 công thức KPI trong meta.kpi_definition (COUNT(*) & 3 cờ usable)
--   - Thay SourceFileName + SourceFileSHA256 -> SourceFileID INT
--   - Thay LoadBatchID + LoadedAtUTC + QualityRuleVersion -> LoadBatchKey INT
--   - Bỏ PickupDateTime, DropoffDateTime, TripCount, HasDQIssue (GIỮ StoreAndFwdFlag)
--   - Gỡ uq_fact_source_lineage + 10 secondary indexes cũ; giữ PK + PickupDateKey + PickupZoneKey
-- Lưu ý: DROP COLUMN trên bảng lớn chỉ đánh dấu metadata; để thu hồi dung lượng vật lý
--        nếu bảng đã nạp sẵn hàng chục triệu dòng, cần TRUNCATE & nạp lại (hoặc VACUUM FULL).
-- ============================================================================
BEGIN;

-- 1. Nâng cấp meta.batch_log (bổ sung batch_key & quality_rule_version)
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'meta' AND table_name = 'batch_log' AND column_name = 'batch_key'
    ) THEN
        ALTER TABLE meta.batch_log ADD COLUMN batch_key SERIAL NOT NULL;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'meta.batch_log'::regclass AND conname = 'uq_batch_log_key'
    ) THEN
        ALTER TABLE meta.batch_log ADD CONSTRAINT uq_batch_log_key UNIQUE (batch_key);
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'meta' AND table_name = 'batch_log' AND column_name = 'quality_rule_version'
    ) THEN
        ALTER TABLE meta.batch_log ADD COLUMN quality_rule_version VARCHAR(32) NOT NULL DEFAULT 'v1.2';
    END IF;
END $$;

-- 2. Cập nhật 6/10 công thức KPI trong meta.kpi_definition
UPDATE meta.kpi_definition SET formula = 'COUNT(*)'
WHERE kpi_code = 'TRIPS_GROSS' AND kpi_version = 'v1.0';

UPDATE meta.kpi_definition SET formula = 'SUM("FareAmount") / NULLIF(COUNT(*),0)'
WHERE kpi_code = 'AVG_FARE' AND kpi_version = 'v1.0';

UPDATE meta.kpi_definition SET formula = 'SUM("TripDistanceMiles") / NULLIF(COUNT(*),0)'
WHERE kpi_code = 'AVG_DISTANCE' AND kpi_version = 'v1.0';

UPDATE meta.kpi_definition SET formula = 'SUM("TripDurationSeconds") / 60 / NULLIF(COUNT(*),0)'
WHERE kpi_code = 'AVG_DURATION' AND kpi_version = 'v1.0';

UPDATE meta.kpi_definition SET formula = 'SUM("PassengerCount")::numeric / NULLIF(COUNT(*),0)'
WHERE kpi_code = 'AVG_PASSENGERS' AND kpi_version = 'v1.0';

UPDATE meta.kpi_definition
SET formula = '(COUNT(*) FILTER (WHERE NOT ("IsTimeUsable" AND "IsDistanceUsable" AND "IsAmountUsable")))::numeric / NULLIF(COUNT(*),0)'
WHERE kpi_code = 'DQ_ISSUE_RATE' AND kpi_version = 'v1.0';

-- 3. Gỡ ràng buộc/index cũ thừa (lũy đẳng)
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

-- 4. Chuyển đổi cột trên dds."FactTaxiTrip" (40 -> 33 cột, giữ StoreAndFwdFlag)
DO $$
DECLARE
    unmapped_files bigint;
    unmapped_batches bigint;
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'dds' AND table_name = 'FactTaxiTrip' AND column_name = 'SourceFileID'
    ) THEN
        ALTER TABLE dds."FactTaxiTrip" ADD COLUMN "SourceFileID" INT NOT NULL DEFAULT 0;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'dds' AND table_name = 'FactTaxiTrip' AND column_name = 'LoadBatchKey'
    ) THEN
        ALTER TABLE dds."FactTaxiTrip" ADD COLUMN "LoadBatchKey" INT NOT NULL DEFAULT 0;
    END IF;

    -- Backfill SourceFileID nếu cột cũ SourceFileName / SourceFileSHA256 còn tồn tại
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'dds' AND table_name = 'FactTaxiTrip' AND column_name = 'SourceFileName'
    ) THEN
        UPDATE dds."FactTaxiTrip" f
        SET "SourceFileID" = m.file_id
        FROM meta.file_manifest m
        WHERE f."SourceFileID" = 0
          AND (f."SourceFileName" = m.file_name OR f."SourceFileSHA256" = m.file_sha256);

        SELECT COUNT(*) INTO unmapped_files FROM dds."FactTaxiTrip" WHERE "SourceFileID" = 0;
        IF unmapped_files > 0 THEN
            RAISE EXCEPTION 'Không thể migration v1.3: có % dòng FactTaxiTrip không khớp meta.file_manifest', unmapped_files;
        END IF;
    END IF;

    -- Backfill LoadBatchKey nếu cột cũ LoadBatchID còn tồn tại
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'dds' AND table_name = 'FactTaxiTrip' AND column_name = 'LoadBatchID'
    ) THEN
        UPDATE dds."FactTaxiTrip" f
        SET "LoadBatchKey" = b.batch_key
        FROM meta.batch_log b
        WHERE f."LoadBatchKey" = 0
          AND f."LoadBatchID" = b.batch_id;

        SELECT COUNT(*) INTO unmapped_batches FROM dds."FactTaxiTrip" WHERE "LoadBatchKey" = 0;
        IF unmapped_batches > 0 THEN
            RAISE NOTICE 'Cảnh báo: có % dòng FactTaxiTrip cũ không khớp meta.batch_log (giữ LoadBatchKey = 0)', unmapped_batches;
        END IF;
    END IF;

    -- Xóa 9 cột cũ (giữ nguyên StoreAndFwdFlag)
    ALTER TABLE dds."FactTaxiTrip"
        DROP COLUMN IF EXISTS "PickupDateTime",
        DROP COLUMN IF EXISTS "DropoffDateTime",
        DROP COLUMN IF EXISTS "TripCount",
        DROP COLUMN IF EXISTS "HasDQIssue",
        DROP COLUMN IF EXISTS "QualityRuleVersion",
        DROP COLUMN IF EXISTS "SourceFileName",
        DROP COLUMN IF EXISTS "SourceFileSHA256",
        DROP COLUMN IF EXISTS "LoadBatchID",
        DROP COLUMN IF EXISTS "LoadedAtUTC";
END $$;

-- 5. Đảm bảo 2 secondary index thiết yếu luôn tồn tại (cùng PK = 3 indexes)
CREATE INDEX IF NOT EXISTS idx_fact_pickup_date ON dds."FactTaxiTrip" ("PickupDateKey");
CREATE INDEX IF NOT EXISTS idx_fact_pickup_zone ON dds."FactTaxiTrip" ("PickupZoneKey");

COMMIT;

ANALYZE meta.batch_log;
ANALYZE dds."FactTaxiTrip";
