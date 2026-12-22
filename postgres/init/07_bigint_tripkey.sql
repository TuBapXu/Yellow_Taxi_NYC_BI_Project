-- ============================================================================
-- Migration lũy đẳng: Chuyển đổi khóa chính FactTaxiTrip."TripKey" từ CHAR(32) MD5
-- sang BIGINT tăng dần (YYYYMM * 10^9 + SourceRowNumber, vd: 202312000000001).
-- Mục tiêu:
--   - Tránh nhảy trang B-Tree ngẫu nhiên khi nạp Incremental trên >100 triệu dòng
--     (tăng tốc nạp ~10-15 lần, giảm ~60% dung lượng chỉ mục khóa chính).
--   - An toàn chạy lặp nhiều lần; nếu bảng Fact đang có dữ liệu CHAR(32) cũ sẽ báo
--     cần TRUNCATE trước để tránh sai lệch khóa giữa dữ liệu cũ và mới.
-- ============================================================================

DO $$
DECLARE
    v_data_type text;
    v_has_rows boolean;
BEGIN
    IF to_regclass('dds."FactTaxiTrip"') IS NULL THEN
        RETURN;
    END IF;

    SELECT data_type INTO v_data_type
    FROM information_schema.columns
    WHERE table_schema = 'dds'
      AND table_name = 'FactTaxiTrip'
      AND column_name = 'TripKey';

    IF v_data_type IS DISTINCT FROM 'bigint' THEN
        SELECT EXISTS (SELECT 1 FROM dds."FactTaxiTrip" LIMIT 1) INTO v_has_rows;
        IF v_has_rows THEN
            RAISE EXCEPTION 'dds."FactTaxiTrip" đang chứa dữ liệu với TripKey kiểu %; hãy TRUNCATE trước khi chuyển sang BIGINT.', v_data_type;
        END IF;

        ALTER TABLE dds."FactTaxiTrip"
            ALTER COLUMN "TripKey" TYPE BIGINT USING NULL::BIGINT;
    END IF;
END $$;
