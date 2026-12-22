# UP05 — Báo cáo Kiểm thử Tích hợp End-to-End, Diễn tập Sự cố (`docker kill`) & Chạy tiếp theo Chặng (Stage-Level Checkpoint Resume) (TTU, STINH — 19/12/2026)

## 1. Phạm vi & Môi trường Kiểm thử

- **Nhánh làm việc:** `feat/up05-e2e-integration-tests` (phát triển từ `origin/feat/up04-master-etl-resilience` commit `77c667f` trên nền `origin/main` đã gộp UP01 + UP02 + UP03).
- **Script kiểm thử tự động:** `scripts/test_up05_e2e.py` (chạy từ host bằng Python 3 stdlib + Docker CLI).
- **Cách ly an toàn tuyệt đối:**
  - Toàn bộ 8 kịch bản (`E1..E8`) chạy trên CSDL tạm `dw_up05_e2e_test` (khởi tạo lại từ `01_init.sql` + `02_metadata_upgrade.sql` + `03_pipeline_monitor_view.sql`, tự động `DROP DATABASE` sau khi hoàn tất).
  - Ba kịch bản giả lập mất điện (`docker kill`) thực thi `SIGKILL` thật (`ExitCode = 137`) lên các worker container tạm (`up05-worker-kill-staging`, `up05-worker-kill-fact`, `up05-worker-kill-staged` dùng image `yellow_taxi_nyc_bi_project-mage` trên mạng `yellow_taxi_nyc_bi_project_default`), **không bao giờ chạm `lab-postgres`, `lab-mage` hay CSDL production `DW_DB`**.
  - Gắn `WRITE_BENCHMARK_CSV=false` để không làm bẩn tệp `benchmark_1m.csv` trong kho mã.
- **Lưu ý kiến trúc BI (Cập nhật 20/12/2026):** Nhóm đã triển khai **tầng Pre-Aggregation `mart`** bằng dbt (`5` bảng chiều bổ sung + `7` bảng tổng hợp cộng tính `A1–A7`, tách `payment_type_key` khỏi `A1` sang `A7 agg_payment_monthly`), đồng bộ `TIP_RATE` (`FareAmount > 0`) theo B03 `MR01` và gắn block xây/đối soát `mart` vào cuối cả 2 pipeline Mage (`initial_backfill_pipeline` 8 blocks, `master_etl_pipeline` 9 blocks). Kịch bản **E3** kiểm chứng trực tiếp **10/10 công thức KPI** định nghĩa trong `meta.kpi_definition`.
- **Tệp bằng chứng lưu kèm:**
  - Tổng hợp cấu trúc JSON: `reports/up05/up05_evidence.json` (`overall_status: "PASS"`, `total_duration_seconds: 1150.15`).
  - Log chạy thực tế từng kịch bản (lưu cục bộ tại `reports/up05/logs/`): `e1_multifile_mage_run.log`, `e2_idempotent_rerun.log`, `e4_docker_kill_mid_staging.log`, `e5_docker_kill_post_fact.log`, `e6_hard_gate_fail_and_recovery.log`, `e8_stage_checkpoint_resume_matrix.log`, `e7_up03_full_load_regression.log`.

---

## 2. Cơ chế Phục hồi Nâng cao: Chạy tiếp theo từng Chặng (Stage-Level Checkpoint Resume — Verify-before-Resume)

Sau khi hoàn thiện cơ chế rollback an toàn ở UP04/UP05 ban đầu, pipeline `master_etl_pipeline` đã được nâng cấp lên **Stage-Level Checkpoint Resume** (chế độ mặc định `recovery_mode='resume'`, vẫn hỗ trợ tùy chọn `--recovery-mode rollback` hoặc `force_reload=True` khi cần chạy lại từ đầu):

| Trạng thái lúc mất điện | Kiểm chứng toàn vẹn tự động (`master_recovery.py`) | Hành động khi có điện chạy lại |
| :--- | :--- | :--- |
| **`PROCESSING`** *(đang nạp dở vào Staging)* | Chưa hoàn tất giao dịch COPY của tệp. | Xóa riêng phần dở của tệp đó (không đụng các tệp khác đang giữ checkpoint), đưa về `PENDING` và nạp lại từ đầu. |
| **`STAGED`** *(đã xong Staging, cúp ở Dim / Quarantine / Fact)* | Đếm `staging.raw_yellow_trips` khớp đủ 100% số dòng + khớp `SHA-256` với tệp nguồn trên đĩa. | **Bỏ qua đọc Parquet & COPY (`export_parquet_chunks = SKIPPED`).** Chạy tiếp từ `dbt_staging_and_dims` → `load_quarantine` → `dbt_fact_incremental` → Hard Gate → Publish. *(Nếu Staging bị mất/lệch → tự lùi về `PENDING`).* |
| **`FACT_LOADED`** *(đã xong Fact, cúp giữa Hard Gate)* | Kiểm tra Staging, view `stg_trips_flagged`, `dds."FactTaxiTrip"` (đủ số dòng, `0` trùng `TripKey`, khớp `SHA-256`) và `staging.quarantine` (`Fact + Quarantine = total_rows`). | **Bỏ qua 4 block nặng (`export`, `staging/dims`, `quarantine`, `fact` đều `SKIPPED`), giữ nguyên 100% dòng Fact & `LoadBatchID` cũ.** Chạy thẳng `quality_audit_and_tests` → `record_benchmark_metrics`. *(Nếu chỉ Fact hỏng mà Staging còn nguyên → tự hạ mốc về `STAGED`, vẫn không phải đọc lại Parquet).* |
| **`AUDITED`** *(đã qua Hard Gate, cúp trước chốt cuối)* | Kiểm tra `FactTaxiTrip` + `staging.quarantine` + `staged_rows` khớp 100% `total_rows` & `SHA-256`. | **Bỏ qua toàn bộ 5 block nặng**, chỉ chạy `record_benchmark_metrics` để chốt `PUBLISHED` / `COMPLETED_WITH_QUARANTINE` và nâng `LSET` (hoàn tất < 1 giây). |

- **An toàn dữ liệu khi mất điện thật ở mức CSDL:** `export_parquet_chunks.py` tự động chuyển `staging.raw_yellow_trips` sang chế độ **`LOGGED`** (`relpersistence = 'p'`) cho `master_etl_pipeline` để dữ liệu `STAGED` sống sót qua mất điện đột ngột của máy chủ PostgreSQL.
- **Bảo vệ chống lệch tệp nguồn & đa tệp:** Nếu tệp Parquet trên đĩa bị thay đổi (khác `SHA-256` hoặc số dòng), `scan_parquet_manifest.py` tự động hủy checkpoint cũ và nạp mới; khi nạp tệp mới xen kẽ tệp đang giữ checkpoint, `export_parquet_chunks.py` tuyệt đối không `TRUNCATE` xóa mất checkpoint của tệp kia, còn `FactTaxiTrip.sql` hỗ trợ phạm vi đa tệp qua biến `source_file_names`.

---

## 3. Các Lỗi Tích hợp & Hiệu năng Đã Phát hiện và Khắc phục

| # | Vấn đề phát hiện | Tệp đã khắc phục | Giải pháp đã áp dụng |
| :-: | :--- | :--- | :--- |
| 1 | **Ô nhiễm watermark & step log chéo giữa `initial_backfill_pipeline` và `master_etl_pipeline`.** | `scan_parquet_manifest.py`, `backfill_scan_plan.py`, `export_parquet_chunks.py`, `backfill_core.py` | Bổ sung cờ `enable_master_recovery`, `pipeline_name`, `track_step_run` tách bạch tuyệt đối 2 pipeline. |
| 2 | **Chạy lại lũy đẳng bị vỡ `HARD_GATE_FAILED`.** | 6 block từ `export_parquet_chunks` đến `record_benchmark_metrics` | Truyền cờ `skipped=True` xuyên suốt DAG; 6 block ghi `SKIPPED`, nhả khóa watermark mà không tăng `LSET`. |
| 3 | **Đứt gãy truyền `run_id` / `batch_id` & phạm vi đa tệp qua DAG Mage.** | Toàn bộ 8 block Master + `FactTaxiTrip.sql` + `refresh_quarantine_for_staged_files.sql` | Truyền xuyên suốt `run_id`, `batch_id`, `files_for_transform`, `files_for_audit`, `files_for_publish`; bổ sung biến `source_file_names` cho `FactTaxiTrip` và `target_files` cho macro quarantine. |
| 4 | **Step `RUNNING` mồ côi & zombie PostgreSQL backend sau `docker kill`.** | `lab_project/utils/master_recovery.py` | Đóng toàn bộ step `RUNNING` cũ thành `FAILED`, đóng `batch_log` treo `STARTED`, và gọi `pg_terminate_backend` ngắt zombie ETL backend khi phát hiện crash. |
| 5 | **Bẫy Query Planner PostgreSQL sau `TRUNCATE + COPY` (>10 phút trên 120.000 dòng).** | `export_parquet_chunks.py`, `dbt_staging_and_dims.py`, `FactTaxiTrip.sql`, `dbt_fact_incremental.py`, `quality_audit_and_tests.py` | Bổ sung `ANALYZE staging.raw_yellow_trips` và `ANALYZE` 8 bảng `Dim*`, bật `SET LOCAL jit = off;` và `PGOPTIONS='-c jit=off'`. |
| 6 | **Fallback tìm Zone/Shapefile & tự động `dbt seed` mapping trên DB mới.** | `ingest_spatial_zones.py`, `dbt_staging_and_dims.py` | Tìm fallback về `/home/src/external_data`; tự nạp `seed_vendor_mapping` & `seed_rate_code_mapping` nếu thiếu. |
| 7 | **Bảo vệ `benchmark_1m.csv` khi kiểm thử tự động.** | `scripts/run_master_pipeline.py`, `record_benchmark_metrics.py` | Tôn trọng `WRITE_BENCHMARK_CSV=false` và bổ sung cờ `--no-benchmark`. |

---

## 4. Bảng Tổng hợp Kết quả Kiểm thử End-to-End (E1–E8 & Hồi quy)

| Mã TC | Hạng mục kiểm thử | Dữ liệu / Đầu vào | Kết quả thực tế | Thời lượng | Trạng thái |
| :---: | :--- | :--- | :--- | ---: | :---: |
| **E1** | Nạp đa file đồng thời qua `mage run` | 2 tệp cùng đợt (`2021-01` v1: `2.000` + `2024-01` v2: `2.003` gồm `3` lỗi ép kiểu) | Fact = `4.000`, Quarantine = `3`, `0` cờ giả `DATE_OUT_OF_DOMAIN` trên `2024-01`, `staging.raw_yellow_trips` = `LOGGED ('p')`, `8/8` block `SUCCESS`, `0` Orphan FK, nâng `LSET`. | 124.88s | **PASS** |
| **E2** | Chạy lại lũy đẳng (`mage run` lần 2) | Chạy lại đúng 2 tệp của E1 + gọi lại macro quarantine | Fact = `4.000` (`Delta = 0`), Quarantine = `3` (`Delta = 0`), `2 SUCCESS + 6 SKIPPED`, `LSET` giữ nguyên. | 28.02s | **PASS** |
| **E3** | Sửa rule DQ động & kiểm chứng 10 KPI + cảnh báo động | Sửa live `meta.dq_rule_config` (`100mi → 1mi → OFF → 100mi`) & ngưỡng `DQ_ISSUE_RATE` | `DISTANCE_OUTLIER`: `0 → 3.126 → 0 → 0` dòng; `dq_date_window('2024-01-01') = [2023-12-31, 2024-02-01]`; 10/10 KPI hợp lệ (`REVENUE_USABLE=88.628,51 > REVENUE_GROSS=87.905,06`); cảnh báo `0.001 → True`, `0.99 → False`. | 7.67s | **PASS** |
| **E4** | Cúp điện thật #1: **`docker kill` giữa Staging (`PROCESSING`)** | `2023-12` (`120.000` dòng); `docker kill` khi `PROCESSING` + `export = RUNNING`; phục hồi bằng `mage run` | `ExitCode = 137`; tự rollback `PROCESSING → PENDING`, đóng step `RUNNING → FAILED`, ngắt zombie PG backend, nạp lại sạch `120.000` dòng `PUBLISHED` (`0` trùng, `0` Orphan FK). | 137.19s | **PASS** |
| **E5** | Cúp điện thật #2: **`docker kill` sau Fact (`FACT_LOADED`) → Chạy tiếp thẳng từ Hard Gate** | `2023-12` (`120.000` dòng); `docker kill` khi `FACT_LOADED` + `quality_audit_and_tests = RUNNING`; chạy tiếp qua `run_master_pipeline.py` | `ExitCode = 137`; `recover_stale_batches` xác thực và giữ nguyên checkpoint `FACT_LOADED`; **4 block nặng (`export`, `staging/dims`, `quarantine`, `fact`) đều `SKIPPED` (~0.66s)**; giữ nguyên 100% `120.000` dòng Fact & `LoadBatchID` cũ; chạy thẳng Hard Gate (`29.36s`) → `PUBLISHED` (`0.05s`). Tổng thời gian phục hồi chỉ **~30s** (nhanh gấp 4 lần so với nạp lại từ đầu ~120s). | 125.90s | **PASS** |
| **E6** | Quarantine & **Hard Gate Fail-Safe** | `2023-11` (`1.000` hợp lệ + `2` lỗi `passenger_count`); xóa ép 1 dòng Fact trước Hard Gate | Bắt đúng `HARD_GATE_FAILED`, ghi `FAILED`, nhả khóa watermark **không nâng `LSET`**, bảo toàn `124.000` dòng cũ; chạy lại phục hồi thành `COMPLETED_WITH_QUARANTINE` (`125.000` Fact, `5` Quarantine). | 153.79s | **PASS** |
| **E8** | **Ma trận Chạy tiếp theo Chặng (Stage-Level Checkpoint Resume Matrix)** | **E8a:** `docker kill` #3 tại `STAGED` (`2022-01`, `40.000` dòng) → `mage run`<br>**E8b:** Crash tại `AUDITED` (`2022-02`, `500` dòng) → `mage run`<br>**E8c-1:** Fact hỏng + Staging còn nguyên<br>**E8c-2:** Staging bị xóa trắng | **E8a:** `ExitCode=137`, `export_parquet_chunks = SKIPPED (RESUMED_FROM_STAGED, 0.68s)`, nạp thẳng `40.000` dòng từ Staging cũ sang Fact với đúng `LoadBatchID` cũ → `PUBLISHED`.<br>**E8b:** Cả **5 block nặng đều `SKIPPED` (0.02s/block)**, chỉ chạy `record_benchmark_metrics` (`0.12s`) → `PUBLISHED`.<br>**E8c-1:** Tự hạ mốc `FACT_LOADED → STAGED` (`DOWNGRADE_TO_STAGED`), **vẫn bỏ qua đọc Parquet**, dựng lại đúng `500` dòng Fact.<br>**E8c-2:** Tự lùi về `PENDING` (`ROLLBACK_TO_PENDING`), nạp lại sạch `500` dòng từ Parquet (`0` Orphan FK). | 377.17s | **PASS** |
| **E7** | DB Monitor Views & hồi quy **Full Load 7-block Mage (UP03)** | Kiểm tra `meta.v_pipeline_monitor`, `meta.v_pipeline_run_summary` + chạy `scripts/test_up03.py` (`B1..B4`) | `v_pipeline_run_summary` ghi đủ `18` phiên Master (`0` step treo `RUNNING`); `test_up03.py` in `ALL UP03 TESTS (B1..B4) PASSED 100%!`. | 179.81s | **PASS** |
| **REG** | Hồi quy **UP01** & xác minh an toàn **`DW_DB`** | `scripts/test_up01.py`, `postgres/verify_up01.sql` & kiểm tra `DW_DB` | `DW_DB` nguyên vẹn 100%: `completed_files=37`, `stuck_running=0`, `FactTaxiTrip` `relpersistence='p'`. | ~15s | **PASS** |

---

## 5. So sánh Thời lượng Phục hồi sau Mất điện tại `FACT_LOADED` (E5 — 120.000 dòng)

| Block trong `master_etl_pipeline` | Cơ chế cũ (Rollback & chạy lại từ đầu) | Cơ chế mới (Stage-Level Checkpoint Resume) |
| :--- | :---: | :---: |
| `export_parquet_chunks` | `SUCCESS` (nạp lại 120k dòng) | **`SKIPPED`** (`RESUMED_FROM_FACT_LOADED` — `0.60s`) |
| `dbt_staging_and_dims` | `SUCCESS` (dựng lại Staging + 8 Dim) | **`SKIPPED`** (`RESUMED_PAST_STAGING_AND_DIMS` — `0.02s`) |
| `load_quarantine` | `SUCCESS` (quét lại Quarantine) | **`SKIPPED`** (`RESUMED_PAST_QUARANTINE` — `0.02s`) |
| `dbt_fact_incremental` | `SUCCESS` (xóa & ghi lại 120k Fact) | **`SKIPPED`** (`RESUMED_FROM_FACT_LOADED` — `0.02s`) |
| `quality_audit_and_tests` | `SUCCESS` (chạy Hard Gate) | **`SUCCESS`** (`29.36s`) |
| `record_benchmark_metrics` | `SUCCESS` (chốt `PUBLISHED` + `LSET`) | **`SUCCESS`** (`0.05s`) |
| **Tổng thời gian phục hồi** | **~119.88s** *(phải cấp `LoadBatchID` mới)* | **~30.07s** *(nhanh gấp ~4 lần, giữ nguyên 100% Fact & `LoadBatchID` cũ)* |

---

## 6. Cách Chạy lại Bộ Kiểm thử UP05

```powershell
# Chạy đầy đủ cả 8 kịch bản E1-E8 (tự khởi tạo và tự dọn dw_up05_e2e_test, không đụng DW_DB)
python -u scripts/test_up05_e2e.py

# Tùy chọn giữ lại dw_up05_e2e_test để chụp ảnh truy vấn SQL trên pgAdmin:
python -u scripts/test_up05_e2e.py --keep-db

# Chạy hồi quy riêng UP01 & kiểm tra DW_DB:
python -u scripts/test_up01.py
Get-Content -Raw postgres/verify_up01.sql | docker exec -i lab-postgres psql -U postgres -d DW_DB -v ON_ERROR_STOP=1
```
