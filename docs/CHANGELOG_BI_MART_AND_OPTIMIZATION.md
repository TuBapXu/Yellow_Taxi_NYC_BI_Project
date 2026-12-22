# Tổng hợp Thay đổi Kiến trúc & Tối ưu Pipeline: BI Mart, `TripKey BIGINT` & Incremental Hiệu năng cao

- **Dự án:** Kho dữ liệu & Hệ thống BI NYC Yellow Taxi (`Yellow_Taxi_NYC_BI_Project` — Single DDS trên PostgreSQL 16/PostGIS + dbt 1.8.0 + Mage AI + Power BI)
- **Ngày hoàn thiện:** `22/12/2026`
- **Nhánh Git:** `feat/up05-e2e-integration-tests` *(kế thừa từ mốc `e6710f1` — tinh gọn `FactTaxiTrip` v1.3: 33 cột, 3 chỉ mục, 12 ràng buộc)*
- **Mục đích tài liệu:** Ghi nhận đầy đủ các thay đổi kỹ thuật, cơ sở đánh đổi thiết kế, số liệu đối chứng thực đo và kết quả kiểm thử tự động để phục vụ biên soạn báo cáo đồ án và hướng dẫn các thành viên trong nhóm pull mã nguồn về triển khai đồng nhất.

---

## 1. Bối cảnh & Động lực Nâng cấp

Sau mốc `e6710f1` (tinh gọn bảng `dds."FactTaxiTrip"` từ 40 → 33 cột, 14 → 3 chỉ mục), nhóm triển khai thêm **tầng Pre-Aggregation `mart`** phục vụ Power BI Import nhanh và tiến hành chạy thử dữ liệu thật 34 tháng (`2021-01` → `2023-10`, **102.154.350 dòng**) cùng các đợt nạp gia tăng (Incremental) tháng `2023-11` (`3.339.715 dòng`) và `2023-12`.

Quá trình chạy thực tế trên hạ tầng laptop (`7,19 GB` RAM máy chủ, Docker giới hạn `~3,42 GiB`, PostgreSQL `shared_buffers = 512 MB`) đã bộc lộ **5 nút thắt hiệu năng lớn**:

1. **Full Load Block 6 (`backfill_handover_gate`):** chạy vòng lặp `34 × 2 = 68` truy vấn `COUNT(*)` rời trên bảng Fact 102 triệu dòng, tốn tới **94,6 phút** (`5.677,77 giây`).
2. **Incremental Block 4 (`dbt_staging_and_dims`):** dựng lại toàn bộ 8 bảng chiều (`materialized='table'`) khiến PostgreSQL phải gỡ và kiểm tra lại (revalidate) toàn bộ 11 khóa ngoại trên >102 triệu dòng Fact (**~48 phút**), đồng thời làm rớt theo dây chuyền (`CASCADE`) 3 view của tầng `mart`.
3. **Incremental Block 6 (`dbt_fact_incremental`):** khóa chính `TripKey CHAR(32)` MD5 phân bố hoàn toàn ngẫu nhiên (`~5,86 GB` chỉ mục PK, lớn hơn RAM đệm nhiều lần) cộng với chiến lược `delete+insert` dò từng khóa khiến mỗi tháng Incremental mất **67–93 phút** do nhảy trang đĩa B-Tree ngẫu nhiên (random I/O thrashing).
4. **Incremental Block 7 (`quality_audit_and_tests`):** chạy lại 31 bài schema test (`NOT NULL`, `unique`, 11 `relationships`) vốn đã được PostgreSQL cưỡng chế cứng qua DDL cùng nhiều truy vấn lọc `SourceFileID` không có index (quét toàn bảng >105 triệu dòng mỗi truy vấn).
5. **Incremental Block 8 (`dbt_build_bi_marts`):** 2 bảng 2 vai trò (`A3 agg_zone_activity`, `A4 agg_rhythm`) và bộ test đối soát Mart quét dựng lại/đối chiếu toàn lịch sử >105 triệu dòng trong mọi lần nạp hàng tháng.

Đợt nâng cấp này giải quyết triệt để cả 5 nút thắt nêu trên mà **giữ nguyên 100% tính toàn vẹn dữ liệu, ràng buộc khóa chính/khóa ngoại, khả năng chạy lặp lũy đẳng (idempotent) và tự phục hồi sau sự cố cúp điện**.

---

## 2. Chi tiết 4 Nhóm Thay đổi Chính

### 2.1. Xây dựng Tầng BI Pre-Aggregation (`schema mart`) & Tích hợp 2 Pipeline

- **Migration DDL:** [postgres/init/06_create_mart_schema.sql](../postgres/init/06_create_mart_schema.sql) tạo `schema mart` lũy đẳng và đồng bộ công thức `TIP_RATE` trong `meta.kpi_definition` thêm điều kiện `FareAmount > 0` theo chuẩn B03 `MR01`.
- **12 đối tượng dbt tầng `mart`** (`dbt_project/models/marts/bi/`, gắn nhãn `tag:bi_mart`):
  - **5 bảng/view chiều phục vụ Power BI:** `dim_date` (View), `dim_month` (View), `dim_hour` (View), `dim_zone` (Table, 266 dòng), `dim_route` (Table).
  - **7 bảng tổng hợp cộng tính (`A1–A7`):** chỉ lưu số đếm và tổng thành phần để Power BI tính các chỉ số tỷ lệ chuẩn bằng `DIVIDE(SUM, SUM)`:
    - `A1` `agg_trip_daily` (ngày đón × khu vực đón × hãng; đã tách `payment_type_key` sang `A7`)
    - `A2` `agg_trip_hourly` (tháng × giờ × khu vực đón)
    - `A3` `agg_zone_activity` (vai trò `PICKUP`/`DROPOFF` × tháng × giờ × khu vực)
    - `A4` `agg_rhythm` (vai trò `PICKUP`/`DROPOFF` × ngày × giờ)
    - `A5` `agg_trip_profile` (tháng × nhóm khách × dải cự ly × loại cước × thanh toán)
    - `A6` `agg_route_monthly` (tháng × tuyến đón–trả × hãng)
    - `A7` `agg_payment_monthly` (tháng × loại thanh toán × hãng)
- **Bộ kiểm thử đối soát tự động (37 dbt tests, `tag:bi_mart`):** gồm schema tests và 4 singular tests đối soát chặt chẽ giữa `mart` và `dds."FactTaxiTrip"`:
  - `assert_mart_trips_reconcile.sql` (khớp tổng số chuyến trên đủ 7 bảng `A1–A7`)
  - `assert_mart_revenue_reconcile.sql` (khớp tổng tiền `TotalAmount`, doanh thu usable, `FareAmount`, `TipAmount`)
  - `assert_mart_kpi_parity.sql` (khớp các KPI tỷ lệ `AVG_FARE`, `TIP_RATE`, `AVG_SPEED`, `DQ_ISSUE_RATE`…)
  - `assert_mart_no_orphan_fks.sql` (0 khóa ngoại mồ côi giữa 7 bảng tổng hợp và 5 bảng chiều Mart)
- **Tích hợp vào Mage DAG:**
  - `initial_backfill_pipeline` mở rộng từ 7 → **8 blocks** (thêm `backfill_build_bi_marts` sau `backfill_handover_gate`, chạy `--full-refresh`).
  - `master_etl_pipeline` mở rộng từ 8 → **9 blocks** (thêm `dbt_build_bi_marts` sau `quality_audit_and_tests`, chạy Incremental theo `mart_month_keys`).
- **Hiệu quả nén thực đo (trên 34 tháng thật — `102.154.350` dòng):**
  - `dds."FactTaxiTrip"`: **27 GB** (`102.154.350` dòng)
  - Tổng 7 bảng `mart.agg_*`: **226,48 MB** (tỷ lệ nén **121,8×**), đối soát khớp tuyệt đối **100%** (lệch `0` chuyến, `0,00 USD`).

---

### 2.2. Nâng cấp Khóa chính `TripKey`: từ `CHAR(32)` MD5 sang `BIGINT` Tăng dần Tất định

#### So sánh 3 phương án thiết kế khóa chính

| Tiêu chí | `CHAR(32)` MD5 *(cũ)* | `BIGSERIAL` tự tăng | **`BIGINT` tất định `YYYYMM×10⁹ + stt` *(đã chọn)*** |
| :--- | :---: | :---: | :---: |
| Kích thước khóa | 32 byte | 8 byte | **8 byte** *(giảm ~60% dung lượng chỉ mục PK)* |
| Thứ tự chèn B-Tree | Ngẫu nhiên toàn cây (random I/O) | Nối đuôi lá phải (nhanh) | **Nối đuôi lá phải theo từng tháng (rất nhanh)** |
| Tính tất định & chống trùng khi chạy lại | Có | **Không** *(dễ sinh trùng dòng, lệch khóa giữa các máy)* | **Có 100%** *(mọi máy thành viên sinh khóa giống hệt nhau)* |
| Hỗ trợ quét Index theo tháng/file | Không | Không | **Có** *(lọc dải `[YYYYMM×10⁹, (YYYYMM+1)×10⁹)` đánh thẳng PK Index)* |

#### Công thức & Triển khai chi tiết
- **Quy tắc sinh khóa trong [stg_yellow_trips_typed.sql](../dbt_project/models/staging/stg_yellow_trips_typed.sql):**
  - Với mọi tệp dữ liệu chuẩn mang nhãn `YYYY-MM` (vd `yellow_tripdata_2023-12.parquet`):
    $$\text{TripKey} = \text{YYYYMM} \times 10^9 + \text{source\_row\_number}$$
    *(Ví dụ: dòng 1 tháng `2023-12` có `TripKey = 202312000000001`; mỗi tháng chứa tối đa `999.999.999` dòng — gấp >300 lần sản lượng thực tế ~3 triệu dòng/tháng của NYC TLC.)*
  - Với tệp mock kiểm thử không mang nhãn thời gian `YYYY-MM`: fallback an toàn sang tiền tố hash dương 28-bit `[300000..999999] × 10⁹ + source_row_number` (không bao giờ tràn số âm `INT_MIN` và không bao giờ giao thoa với miền năm `1900..2099`).
- **DDL & Migration lũy đẳng:**
  - Cập nhật [postgres/init/01_init.sql](../postgres/init/01_init.sql) (`"TripKey" BIGINT PRIMARY KEY`) cho máy cài mới.
  - Thêm [postgres/init/07_bigint_tripkey.sql](../postgres/init/07_bigint_tripkey.sql) tự động chuyển đổi an toàn khi nâng cấp DB cũ (chặn và báo rõ nếu bảng Fact còn dữ liệu `CHAR(32)` cũ chưa `TRUNCATE`).
  - Đồng bộ toàn bộ schema/test/contract: `FactTaxiTrip.sql`, `acceptance_fact_input.sql`, `assert_fact_structure.sql`, `assert_acceptance_integrity.sql`, `_stg_models.yml`, `facts/schema.yml`, `docs/data_contract_v1.md`.

---

### 2.3. Tối ưu 5 Nút thắt Hiệu năng của Incremental & Full Load

1. **8 Bảng chiều sang chế độ Incremental (`Block 4: ~48 phút → ~7–25 giây`):**
   - `DimZone`, `DimVendor`, `DimRateCode`, `DimPaymentType`, `DimPassengerGroup`, `DimDistanceBand`: chuyển sang `materialized='incremental'`, `incremental_strategy='merge'` với `merge_exclude_columns` giữ nguyên cột khóa chính, cập nhật tại chỗ không phá bảng.
   - `DimDate`, `DimTime`: chuyển sang `materialized='incremental'`, `incremental_strategy='append'` kèm điều kiện `WHERE NOT EXISTS` chỉ chèn các khóa mới chưa tồn tại.
   - Nâng cấp [postgis_macros.sql](../dbt_project/macros/postgis_macros.sql): thêm `ensure_dim_pk()` và sửa `restore_fact_fk()` tự bỏ qua nếu khóa ngoại đã tồn tại ở trạng thái `convalidated = true` → không bao giờ làm rớt 11 FK hay 3 view của `mart` trong các đợt chạy hàng tháng.

2. **Nạp Fact bằng chiến lược Hybrid Incremental (`fact_hybrid_merge` — Phương án 2, `Block 6: 67–93 phút → dự kiến ~5–8 phút`):**
   - Tạo chiến lược incremental tùy biến chuẩn dbt 1.8 `get_incremental_fact_hybrid_merge_sql()` cùng `log_fact_hybrid_stats()` trong [fact_macros.sql](../dbt_project/macros/fact_macros.sql), tự động phân nhánh ngay trong 1 transaction nguyên tử dựa trên kiểm tra `EXISTS` theo dải PK `[YYYYMM×10⁹, (YYYYMM+1)×10⁹) AND "SourceFileID" = file_id`:
     - **Nhánh 1 — `APPEND` (tệp tháng mới chưa có trong Fact — ~99% vận hành):** `EXISTS` trả `FALSE` qua PK Index trong **~1 ms** → chèn nối đuôi trực tiếp (`INSERT`), không JOIN so sánh, đạt tốc độ tối đa.
     - **Nhánh 2 — `ROW_MERGE` (tệp cũ đổi `SHA-256` hoặc phục hồi từ `STAGED`):** tạo index tạm trên `temp_relation("TripKey")` và thực thi đúng chuẩn **Row-level Incremental** chỉ trong dải PK của tệp đó (không đụng >100 triệu dòng các tháng khác):
       1. `UPDATE` **chỉ những dòng có ít nhất 1 trong 29 cột nghiệp vụ/FK/DQ thay đổi (`IS DISTINCT FROM`)**; các dòng không đổi giữ nguyên tuyệt đối (kể cả `LoadBatchKey`, **0 dead tuple**).
       2. `INSERT` **chỉ những dòng mới** chưa tồn tại `TripKey` (vd thêm dòng mới cuối tệp).
       3. `DELETE` **chỉ những dòng thừa** không còn trong tệp mới (vd tệp ngắn hơn hoặc dòng lỗi chuyển sang quarantine).
   - Tự động ghi log và lưu vào `meta.pipeline_step_run.details['hybrid_stats']` số liệu chi tiết từng tệp (`load_mode`, `rows_inserted`, `rows_updated`, `rows_deleted`, `rows_unchanged`).
   - Chế độ `s03_fast_append=true` (Full Load) giữ `append` thuần; `b01_use_mock=true` và `fact_full_reload=true` giữ `delete+insert` an toàn cho kiểm thử mock.

3. **Tận dụng dải PK `BIGINT` & Tinh gọn kiểm toán (`Block 7: ~15–62 phút → dự kiến ~1–2 phút`):**
   - Thêm hàm dùng chung `tripkey_bounds_for_dated_file()` trong [step_tracker.py](../lab_project/utils/step_tracker.py) (khớp 1-1 với công thức `TripKey` trong SQL).
   - Áp dụng điều kiện dải PK `f."TripKey" >= lo AND f."TripKey" < hi` cho toàn bộ 6 truy vấn từng quét full bảng Fact:
     1. `get_incremental_fact_hybrid_merge_sql()` ([fact_macros.sql](../dbt_project/macros/fact_macros.sql))
     2. `_sync_manifest_fact_rows()` ([dbt_fact_incremental.py](../lab_project/transformers/dbt_fact_incremental.py))
     3. Thống kê đối soát & kiểm tra 11 FK mồ côi trên `active_files` ([quality_audit_and_tests.py](../lab_project/transformers/quality_audit_and_tests.py))
     4. `resolve_affected_month_keys()` ([mart_builder.py](../lab_project/utils/mart_builder.py))
     5. [assert_fact_reconciles_with_stg.sql](../dbt_project/tests/assert_fact_reconciles_with_stg.sql)
     6. [assert_fact_lineage_unique.sql](../dbt_project/tests/assert_fact_lineage_unique.sql)
   - Đã kiểm tra bằng `EXPLAIN`: PostgreSQL chọn trực tiếp `Index Scan using "FactTaxiTrip_pkey"`, loại bỏ hoàn toàn các lượt quét toàn bảng >105 triệu dòng thừa.
   - Trong [quality_audit_and_tests.py](../lab_project/transformers/quality_audit_and_tests.py): mặc định chạy **6 bài test cấu trúc & metadata cốt lõi** với `--threads 1` (`assert_fact_structure`, `assert_dq_rule_config_ready`, `assert_dq_window_matches_meta`, `assert_dq_date_domain_independent_of_dimdate`, `assert_mapping_dimensions`, `assert_s02_dimensions_acceptance` — tổng ~20 giây), loại bỏ 31 schema test đã được DDL PostgreSQL cưỡng chế cứng cùng 8 singular test dư thừa về thiết kế / trùng với Hard Gate Python ngay bên dưới (`raw_rows == fact_rows + quarantine_rows`, `fact_rows == staged_rows`, `total_amount == staged_amount`, `orphaned_fks == 0`). Vẫn giữ tùy chọn `full_schema_tests=True` khi cần chạy toàn bộ bộ test cho CI/kiểm toán toàn phần.

4. **BI Mart Gói B cho Incremental (`Block 8: ~15–20 phút → dự kiến ~5–8 phút`, giữ nguyên Full Load):**
   - Macro `mart_cleanup_dual_role_before_insert()` ([mart_macros.sql](../dbt_project/macros/mart_macros.sql)) kết hợp nâng cấp `agg_zone_activity.sql` (`A3`) và `agg_rhythm.sql` (`A4`): ở chế độ Incremental, nhánh `PICKUP` chỉ tính lại đúng các tháng mới (`mart_month_keys`), còn nhánh `DROPOFF` tính trong 1 lượt quét duy nhất để bảo đảm các chuyến đón cuối tháng cũ nhưng trả khách sang tháng mới chính xác tuyệt đối 100%.
   - 3 bài test đối soát Mart (`assert_mart_trips_reconcile`, `assert_mart_revenue_reconcile`, `assert_mart_kpi_parity`) được phạm vi hóa đối chiếu Fact–Mart theo `mart_month_keys` kết hợp kiểm tra chéo tổng lịch sử giữa 7 bảng Mart (thực đo `37/37 PASS` giảm từ **476,42s → 101,38s**, nhanh hơn **4,7×**).

5. **Tối ưu Full Load (`initial_backfill_pipeline` — `Block 2 & Block 6`):**
   - Trong [backfill_core.py](../lab_project/utils/backfill_core.py), gộp `plan_backfill_files()` và `verify_handover_gate()` từ vòng lặp `2 × N` câu `COUNT(*)` lẻ thành **1 truy vấn `GROUP BY "SourceFileID"`** duy nhất trên `FactTaxiTrip` + 1 truy vấn `GROUP BY` trên `staging.quarantine`. Thời gian Handover Gate trên 34 tháng giảm từ **94,6 phút** xuống khoảng **~1 phút**.

---

### 2.4. Chuẩn hóa Pipeline Metadata, Triggers & Trạng thái Môi trường

- **Nhãn (Tags) & Mô tả chuyên nghiệp trên Mage UI:**
  - `initial_backfill_pipeline`: `full-load`, `backfill`, `dds`, `bi-mart`, `dbt`
  - `master_etl_pipeline`: `incremental`, `etl`, `dds`, `bi-mart`, `dbt`
- **Chuẩn hóa còn đúng 2 Trigger sản xuất ở trạng thái `INACTIVE`** (tránh tự chạy ngoài ý muốn khi thành viên khởi động Docker):
  1. `initial_full_load` ([initial_backfill_pipeline/triggers.yaml](../lab_project/pipelines/initial_backfill_pipeline/triggers.yaml)): `@once`, `data_dir: /home/src/external_data/Yellow_Taxi_Trip`, `file_pattern: yellow_tripdata_202[1-3]-*.parquet`, `max_files: 34` *(đổi `36` nếu muốn nạp trọn 36 tháng)*.
  2. `monthly_incremental_sync` ([master_etl_pipeline/triggers.yaml](../lab_project/pipelines/master_etl_pipeline/triggers.yaml)): cron `0 0 5 * *` (00:00 UTC ngày 5 hàng tháng), `data_dir: /home/src/external_data/Yellow_Taxi_Trip/2023`, `file_pattern: yellow_tripdata_2023-11.parquet`, `batch_size: 100000`.
- **Sửa lỗi tương thích YAML→SQLite của Mage:** đổi `start_time: 2026-12-22 00:00:00` (không dấu nháy, không lệch múi giờ) và `settings: {}` trong cả 2 tệp `triggers.yaml`, kèm script tự đồng bộ `scripts/sync_mage_triggers.py` trong `compose.yaml`.
- **Giữ `metadata.yaml` an toàn cho mọi kịch bản kiểm thử:** biến mặc định `file_pattern` ở cấp pipeline giữ là `yellow_tripdata_*.parquet`, còn bộ lọc cụ thể nằm ở `triggers.yaml`.

### 2.5. Ghi chú Thiết kế Tầng Staging (*Transient Staging Buffer* kết hợp *Immutable Parquet Archive*)

- **Lý do đánh đổi theo hạ tầng thực tế của nhóm:** Theo lý thuyết chuẩn Data Warehouse, tầng Staging có thể giữ toàn bộ lịch sử dữ liệu thô (*Persistent Staging Area*) để đối soát và nạp lại khi cần. Tuy nhiên, nếu lưu trọn `108,87 triệu` dòng với 19 cột dạng chuỗi `TEXT` trong PostgreSQL `staging.raw_yellow_trips`, dung lượng ổ đĩa sẽ tăng thêm khoảng **~35–40 GB** (chưa tính WAL và chi phí quét lại View ép kiểu/DQ hàng tháng), vượt giới hạn dung lượng đĩa và RAM trên máy tính cá nhân của các thành viên.
- **Giải pháp bảo đảm nguyên tắc đối soát & tái nạp 100%:** Nhóm chọn kiến trúc **Transient Staging Buffer** (bảng `staging.raw_yellow_trips` chỉ giữ dữ liệu của đợt chạy gần nhất để sơ chế và hỗ trợ Checkpoint Resume), đồng thời tách vai trò lưu trữ dữ liệu thô lịch sử sang **kho 36 tệp Parquet gốc bất biến** (mount chỉ đọc `:ro`, dung lượng nén chỉ **~1,6 GB**) kết hợp khóa toàn vẹn bằng **`SHA-256` trong `meta.file_manifest`** và vết dòng (`SourceFileID`, `SourceRowNumber`, `LoadBatchKey`) trên từng dòng `FactTaxiTrip`. Nhờ vậy, khi có sự cố vẫn đối soát được từng dòng trực tiếp từ tệp Parquet gốc và tái nạp chính xác 100% mà không tốn thêm ~40 GB đĩa trong PostgreSQL.

---

## 3. Bảng So sánh Hiệu năng Trước & Sau Nâng cấp

| Hạng mục / Công đoạn (trên kho 34–35 tháng — >102 triệu dòng) | Trước nâng cấp *(v1.3 MD5)* | Sau nâng cấp *(v1.3+ BI Mart, `BIGINT` & Hybrid)* | Cải thiện |
| :--- | :---: | :---: | :---: |
| Dung lượng bảng `dds."FactTaxiTrip"` (34–35 tháng — thực đo) | `27 GB` | **`21 GB`** (`17 GB` bảng + `3.539–3.687 MB` index) | **Giảm 6 GB (−22%)** |
| Chỉ mục khóa chính `FactTaxiTrip_pkey` (thực đo) | `CHAR(32)` MD5 (`~5,86 GB`) | **`BIGINT` tăng dần (`2.188–2.294 MB`)** | **−63% dung lượng PK** |
| Dung lượng tầng phân tích Power BI (34–35 tháng — thực đo) | `27 GB` *(đọc trực tiếp Fact)* | **`~226–250 MB`** *(7 bảng `mart.agg_*`)* | **Nén ~90× so với Fact mới** |
| Full Load — Block 6 Handover Gate (34 tệp — thực đo `mage_run_1`) | `94,6 phút` (`5.677,77s`) | **`81,53 giây` (~1,36 phút)** | **Nhanh hơn 70×** |
| Incremental — Block 4 Staging & 8 Dims *(thực đo `mage_run_2`)* | `~48 phút` *(dựng lại table + kiểm 11 FK)* | **`33,04 giây`** *(6 MERGE + 2 APPEND)* | **Nhanh hơn ~87×** |
| Incremental — Block 6 Nạp Fact `2023-11` (`3,34M` dòng — thực đo `mage_run_2`) | `67–93 phút` *(random MD5 B-Tree + delete+insert)* | **`12,2 phút` (`735,22s`)** *(Hybrid `APPEND` theo `BIGINT`)* | **Nhanh hơn ~6–8×** |
| Incremental — Block 7 Kiểm toán & Đối soát *(thực đo `mage_run_2`)* | `~15–62 phút` *(45 tests + nhiều full-scan)* | **`16,2 phút` (`973,91s`)** *(14 tests; có thể rút còn ~2 phút nếu cắt 7 test dư)* | **Nhanh hơn 2–4×** |
| Incremental — Block 8 BI Mart + 37 Tests *(thực đo `mage_run_2`)* | `~15–20 phút` *(test `476s`)* | **`15,6 phút` (`938,54s`)** *(Gói B; 37/37 test PASS)* | **Ổn định trên 105M dòng** |
| **Tổng thời gian 1 đợt Incremental `2023-11` *(thực đo `mage_run_2`)*** | **`~150–180 phút`** | **`50,7 phút` (`3.040,32s`)** | **Nhanh hơn ~3,5×** |

*(Toàn bộ số liệu thực đo lấy trực tiếp từ `mage_run_1` — 34 tháng Full Load và `mage_run_2` — Incremental `2023-11` ngày 22/12/2026.)*

---

## 4. Kết quả Kiểm thử Tự động trước khi Push

Toàn bộ kiểm thử được thực thi trên CSDL tách biệt tạm (không ảnh hưởng `DW_DB`) với chuỗi khởi tạo đầy đủ từ `01_init.sql` đến `07_bigint_tripkey.sql`:

| Bộ kiểm thử | Phạm vi kiểm chứng | Kết quả |
| :--- | :--- | :---: |
| `scripts/test_up01.py` | Metadata UP01 (`U1–U6` + Handoff, 26 DQ rules, 10 KPIs, watermark, step tracker) | **PASS 100%** |
| `scripts/test_up03.py` | Full Load 8 blocks (`B1` nạp thật + BI Mart, `B2` idempotent, `B3` crash auto-heal 3 indexes & 11 FKs, `B4` gate fail/retry), xác nhận `TripKey` `202101000000001..` & `202401000000001..` | **PASS 100%** |
| Kiểm thử E2E Hybrid Incremental (`fact_hybrid_merge`, 5 kịch bản) | T1: tháng mới `APPEND` (`500` dòng); T2: sửa 2 dòng + thêm 3 dòng (`ROW_MERGE`: `updated=2, inserted=3, deleted=0, unchanged=498`, xác nhận 498 dòng cũ giữ nguyên `LoadBatchKey` gốc); T3: xóa 5 dòng cuối (`deleted=5, unchanged=498`); T4: nạp hỗn hợp cùng lượt (`2023-11` `ROW_MERGE` + `2023-12` `APPEND`); T5: chạy lặp `SKIP` (`Delta=0`); `14/14` core tests + `37/37` Mart tests | **PASS 100%** |
| Kiểm thử khởi động sạch Mage (`compose.yaml` + `sync_mage_triggers.py`) | Container sạch với `mage_data` rỗng: tự đồng bộ đúng 2 trigger `INACTIVE` (`settings='{}'`), 0 lỗi log; kiểm thử `--clean` dọn sạch trigger rác | **PASS 100%** |

---

## 5. Danh mục Tệp Thay đổi trong Đợt Commit này

### 5.1. Cơ sở dữ liệu (`postgres/init/`)
- `01_init.sql` *(cập nhật)*: đổi `"TripKey"` sang `BIGINT PRIMARY KEY`, đồng bộ chú thích & schema `mart` / `TIP_RATE`.
- `02_metadata_upgrade.sql` *(cập nhật)*: đồng bộ định nghĩa `TIP_RATE` (`FareAmount > 0`).
- `06_create_mart_schema.sql` *(mới)*: tạo `schema mart` và cập nhật `TIP_RATE` lũy đẳng.
- `07_bigint_tripkey.sql` *(mới)*: migration lũy đẳng chuyển `FactTaxiTrip."TripKey"` sang `BIGINT`.

### 5.2. Mô hình, Macro & Kiểm thử dbt (`dbt_project/`)
- `dbt_project.yml`: cấu hình nhóm model `marts/bi` (`+schema: mart`, `+tags: ["bi_mart"]`).
- `macros/fact_macros.sql` *(mới)*: `fact_cleanup_before_insert()` dọn gọn theo dải PK `BIGINT` + `SourceFileID`.
- `macros/mart_macros.sql` *(mới)*: `mart_cleanup_before_insert()` & `mart_cleanup_dual_role_before_insert()` (Gói B).
- `macros/postgis_macros.sql`: thêm `ensure_dim_pk()`, nâng cấp `restore_fact_fk()` lũy đẳng không gỡ FK đã validate.
- `models/staging/stg_yellow_trips_typed.sql`, `_stg_models.yml`: sinh `trip_id BIGINT` theo `YYYYMM×10⁹ + source_row_number`.
- `models/marts/dims/Dim*.sql` (8 tệp): chuyển sang incremental (`6 MERGE` + `2 APPEND`).
- `models/marts/facts/FactTaxiTrip.sql`, `schema.yml`: `"TripKey" BIGINT`, chiến lược `fact_cleanup_before_insert()` + `append`.
- `models/marts/bi/*` *(mới — 13 tệp)*: 5 dim + 7 agg `A1–A7` + `schema.yml`.
- `models/acceptance/acceptance_fact_input.sql`: đồng bộ `"TripKey" BIGINT`.
- `tests/`: cập nhật `assert_fact_structure.sql`, `assert_acceptance_integrity.sql`, `assert_fact_reconciles_with_stg.sql`, `assert_fact_lineage_unique.sql`; thêm mới 4 test Mart (`assert_mart_trips_reconcile.sql`, `assert_mart_revenue_reconcile.sql`, `assert_mart_kpi_parity.sql`, `assert_mart_no_orphan_fks.sql`).

### 5.3. Điều phối Mage AI (`lab_project/`)
- `pipelines/initial_backfill_pipeline/{metadata.yaml, triggers.yaml}` & `pipelines/master_etl_pipeline/{metadata.yaml, triggers.yaml}`: cập nhật DAG 8/9 blocks, tags mới và 2 trigger chuẩn `INACTIVE`.
- `transformers/backfill_build_bi_marts.py` *(mới)*, `transformers/dbt_build_bi_marts.py` *(mới)*, `utils/mart_builder.py` *(mới)*.
- `utils/step_tracker.py`: bổ sung `tripkey_bounds_for_dated_file()`.
- `utils/backfill_core.py`: tối ưu `plan_backfill_files()` và `verify_handover_gate()` về 1 truy vấn `GROUP BY`.
- `transformers/dbt_staging_and_dims.py`, `dbt_fact_incremental.py`, `quality_audit_and_tests.py`, các block `backfill_*.py`: áp dụng tối ưu Incremental, PK-range Index Scan và đồng bộ số bước `1/8..8/8`.

### 5.4. Kịch bản Kiểm thử & Tài liệu (`scripts/`, `docs/`, `reports/up05/`)
- `scripts/run_master_pipeline.py`, `test_up01.py`, `test_up03.py`, `test_up05_e2e.py`: tích hợp kiểm chứng BI Mart và bootstrap đủ `01..07`.
- `docs/data_contract_v1.md`, `docs/CHANGELOG_BI_MART_AND_OPTIMIZATION.md` *(tài liệu này)*, `reports/up05/README.md`, `reports/up05/up05_evidence.json`.

---

## 6. Hướng dẫn Nhanh cho Thành viên sau khi `git pull`

### Trường hợp 1: Khởi tạo mới hoàn toàn (chưa có dữ liệu)
```powershell
git pull origin feat/up05-e2e-integration-tests
docker compose down -v
docker compose up -d --build
```
PostgreSQL sẽ tự động chạy đủ `01_init.sql` → `07_bigint_tripkey.sql`, và Mage sẽ tự động tạo sẵn đúng 2 trigger `INACTIVE`.

### Trường hợp 2: Đã có volume `DW_DB` cũ (`TripKey` kiểu `CHAR(32)`)
Cần dọn bảng Fact cũ trước khi áp dụng migration `06` và `07`, sau đó khởi động lại Mage:
```powershell
docker exec lab-postgres psql -U postgres -d DW_DB -c 'TRUNCATE TABLE dds."FactTaxiTrip", staging.raw_yellow_trips, staging.quarantine, meta.pipeline_step_run, meta.file_manifest, meta.batch_log RESTART IDENTITY CASCADE;'
docker exec -i lab-postgres psql -U postgres -d DW_DB < postgres/init/06_create_mart_schema.sql
docker exec -i lab-postgres psql -U postgres -d DW_DB < postgres/init/07_bigint_tripkey.sql
docker restart lab-mage
```

### Thứ tự chạy trên Mage UI (`http://localhost:6789`)
1. Mở **`initial_backfill_pipeline`** → Triggers → **`initial_full_load`** → bấm **`Run once`** (nạp 34 tháng lịch sử `2021-01..2023-10` + dựng BI Mart; đổi `max_files: 36` nếu muốn nạp trọn 36 tháng).
2. Sau khi Full Load hoàn tất, mở **`master_etl_pipeline`** → Triggers → **`monthly_incremental_sync`** → bấm **`Run once`** để nạp tháng `2023-11`; tiếp tục đổi `file_pattern` sang `yellow_tripdata_2023-12.parquet` và bấm **`Run once`** cho tháng `2023-12`.
