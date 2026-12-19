# UP05 — Báo cáo Kiểm thử Tích hợp End-to-End & Diễn tập Sự cố (`docker kill`) (TTU, STINH — 19/12/2026)

## 1. Phạm vi & Môi trường Kiểm thử

- **Nhánh làm việc:** `feat/up05-e2e-integration-tests` (phát triển từ `origin/feat/up04-master-etl-resilience` commit `77c667f` trên nền `origin/main` đã gộp UP01 + UP02 + UP03).
- **Script kiểm thử tự động:** `scripts/test_up05_e2e.py` (chạy từ host bằng Python 3 stdlib + Docker CLI).
- **Cách ly an toàn tuyệt đối:**
  - Toàn bộ 7 kịch bản phá hủy/giả lập sự cố chạy trên CSDL tạm `dw_up05_e2e_test` (khởi tạo lại từ `01_init.sql` + `02_metadata_upgrade.sql` + `03_pipeline_monitor_view.sql`, tự động `DROP DATABASE` sau khi hoàn tất).
  - Hai kịch bản giả lập mất điện (`docker kill`) thực thi `SIGKILL` thật (`ExitCode = 137`) lên các worker container tạm (`up05-worker-kill-staging`, `up05-worker-kill-fact` dùng image `yellow_taxi_nyc_bi_project-mage` trên mạng `yellow_taxi_nyc_bi_project_default`), **không bao giờ chạm `lab-postgres`, `lab-mage` hay CSDL production `DW_DB`**.
  - Gắn `WRITE_BENCHMARK_CSV=false` để không làm bẩn tệp `benchmark_1m.csv` trong kho mã.
- **Lưu ý kiến trúc BI:** Nhóm đã chốt không dựng tầng `mart` SQL riêng do Power BI xây dựng trực tiếp các Measure trên Single DDS (`dds."FactTaxiTrip"` + 8 bảng chiều); thay vào đó, kịch bản **E3** kiểm chứng trực tiếp **10/10 công thức KPI** định nghĩa trong `meta.kpi_definition` trên `dds."FactTaxiTrip"` kèm cơ chế bật/tắt ngưỡng cảnh báo động.
- **Tệp bằng chứng lưu kèm:**
  - Tổng hợp cấu trúc JSON: `reports/up05/up05_evidence.json` (`overall_status: "PASS"`, `total_duration_seconds: 888.74`).
  - Log chạy thực tế từng kịch bản: `reports/up05/logs/e1_multifile_mage_run.log`, `e2_idempotent_rerun.log`, `e4_docker_kill_mid_staging.log`, `e5_docker_kill_post_fact.log`, `e6_hard_gate_fail_and_recovery.log`, `e7_up03_full_load_regression.log`.

---

## 2. Các Lỗi Tích hợp & Hiệu năng Phát hiện và Đã Khắc phục trong UP05

Trong quá trình kiểm toán tích hợp UP04 với UP01–UP03 và chạy diễn tập `docker kill` thực tế, đã phát hiện và vá triệt để **7 vấn đề thực chiến**:

| # | Vấn đề phát hiện | Tệp đã khắc phục | Giải pháp đã áp dụng |
| :-: | :--- | :--- | :--- |
| 1 | **Ô nhiễm watermark & step log chéo giữa `initial_backfill_pipeline` và `master_etl_pipeline`:** các block dùng chung (`scan_parquet_manifest`, `export_parquet_chunks`) ghi cứng `master_etl_pipeline` dù được gọi từ Backfill. | `scan_parquet_manifest.py`, `backfill_scan_plan.py`, `export_parquet_chunks.py`, `backfill_core.py` | Bổ sung cờ `enable_master_recovery`, `pipeline_name`, `track_step_run` để tách bạch tuyệt đối 2 pipeline. |
| 2 | **Chạy lại lũy đẳng trên `master_etl_pipeline` bị vỡ `HARD_GATE_FAILED`:** khi mọi file đều `SKIP_ALREADY_LOADED`, các block sau vẫn chạy và báo không thấy file trong staging. | `export_parquet_chunks.py`, `dbt_staging_and_dims.py`, `load_quarantine.py`, `dbt_fact_incremental.py`, `quality_audit_and_tests.py`, `record_benchmark_metrics.py` | Truyền cờ `skipped=True` xuyên suốt DAG; toàn bộ 6 block sau ghi `SKIPPED` vào `meta.pipeline_step_run`, nhả khóa watermark mà không tăng `LSET`. |
| 3 | **Đứt gãy truyền `run_id` & `batch_id` qua DAG Mage:** `dbt_staging_and_dims` và `load_quarantine` không chuyển tiếp `run_id`/`batch_id`, làm `release_watermark_run` không khớp `active_run_id` khi fail và làm phân mảnh phiên chạy trên `v_pipeline_run_summary`. | `scan_parquet_manifest.py`, `export_parquet_chunks.py`, `dbt_staging_and_dims.py`, `load_quarantine.py`, `dbt_fact_incremental.py`, `quality_audit_and_tests.py`, `record_benchmark_metrics.py`, `run_master_pipeline.py` | Đính `run_id` vào manifest/dict đầu ra, trích đúng upstream trong block đa nhánh (`check_or_ingest_zones` + `export_parquet_chunks`), tự động phạm vi hóa `FactTaxiTrip` theo `load_batch_id` khi nạp đa file; phân biệt `PUBLISHED` vs `COMPLETED_WITH_QUARANTINE`. |
| 4 | **Step `RUNNING` mồ côi & zombie PostgreSQL backend sau `docker kill`:** `recover_stale_master_batches` trước đó chỉ rollback dữ liệu mà chưa đóng các dòng `status = 'RUNNING'` cũ và chưa ngắt các session `idle in transaction` / ETL còn treo từ worker đã chết. | `lab_project/utils/master_recovery.py` | Tự động đóng toàn bộ step `RUNNING` của `run_id` cũ sang `FAILED` (`finished_at = GREATEST(clock_timestamp(), started_at)`) và gọi `pg_terminate_backend` với các zombie ETL backend khi phát hiện crash (đã thực sự bắt và ngắt `pid=15476` ở E4). |
| 5 | **Bẫy Query Planner PostgreSQL sau `TRUNCATE + COPY` (gây treo >10 phút trên 120.000 dòng):** `export_parquet_chunks` chưa chạy `ANALYZE staging.raw_yellow_trips` và 8 bảng `Dim*` mới dựng chưa được `ANALYZE`, kết hợp `jit=on` khiến PostgreSQL chọn Nested Loop Join trên 11 bảng chiều trong `FactTaxiTrip`. | `export_parquet_chunks.py`, `dbt_staging_and_dims.py`, `dbt_project/models/marts/facts/FactTaxiTrip.sql`, `dbt_fact_incremental.py`, `quality_audit_and_tests.py` | Bổ sung `ANALYZE staging.raw_yellow_trips;` ngay sau COPY, `ANALYZE` 8 bảng `Dim*` sau khi dựng, `SET LOCAL jit = off;` trong `pre_hook` của `FactTaxiTrip.sql` và `PGOPTIONS='-c jit=off'` cho các lệnh `dbt`. Thời gian nạp + audit 120.000 dòng ổn định ở mức ~146s–222s thay vì timeout >600s. |
| 6 | **Lỗi không tìm thấy file Zone/Shapefile khi `data_dir` trỏ vào thư mục con chứa Parquet** & thiếu tự nạp seed mapping trên DB mới. | `ingest_spatial_zones.py`, `dbt_staging_and_dims.py` | Fallback tìm `taxi_zone_lookup.csv` & `taxi_zones.shp/.zip` về `/home/src/external_data`; tự chạy `dbt seed` cho `seed_vendor_mapping` & `seed_rate_code_mapping` nếu bảng seed chưa tồn tại. |
| 7 | **`run_master_pipeline.py` ghi đè `benchmark_1m.csv` dù `WRITE_BENCHMARK_CSV=false`.** | `scripts/run_master_pipeline.py`, `record_benchmark_metrics.py` | Tôn trọng biến môi trường `WRITE_BENCHMARK_CSV` và bổ sung cờ CLI `--no-benchmark`. |

---

## 3. Bảng Tổng hợp Kết quả Kiểm thử End-to-End (E1–E7 & Hồi quy)

| Mã TC | Hạng mục kiểm thử | Dữ liệu / Đầu vào | Kết quả kỳ vọng | Kết quả thực tế | Thời lượng | Trạng thái |
| :---: | :--- | :--- | :--- | :--- | ---: | :---: |
| **E1** | Nạp đa file đồng thời qua `mage run lab_project master_etl_pipeline` | 2 tệp cùng đợt (`2021-01` v1: `2.000` dòng sạch + `2024-01` v2: `2.003` dòng gồm `3` lỗi ép kiểu `fare_amount`) | Cả 2 tệp nạp đủ không bị `TRUNCATE` đè lẫn nhau; `2024-01` có `0` cờ giả `DATE_OUT_OF_DOMAIN`; `PUBLISHED` & `COMPLETED_WITH_QUARANTINE`; `LSET` nâng, khóa nhả; 1 `run_id` xuyên suốt 8 block. | Fact = `4.000` (`2.000 + 2.000`), Quarantine = `3` (`TYPE_CAST_ERROR`), `DATE_OUT_OF_DOMAIN` trên `2024-01` = `0`, Orphan FKs = `0`; `run_id = master_20261219T051725Z_a5f411` có `8/8` block `SUCCESS`; `LSET = 2026-12-19T05:19:00Z`, `cet = NULL`. | 113.66s | **PASS** |
| **E2** | Chạy lại lũy đẳng (`mage run` lần 2) & không nhân đôi Quarantine | Chạy lại đúng thư mục 2 tệp của E1 + gọi thêm `refresh_quarantine_for_staged_files` | Không lỗi Hard Gate; 6 block xử lý phía sau ghi `SKIPPED`; `Delta = 0` trên Fact & Quarantine; `LSET` giữ nguyên, khóa nhả sạch. | Fact = `4.000` (`Delta = 0`), Quarantine = `3` (`Delta = 0`); `run_id = master_20261219T051922Z_2ba9a8` ghi `2 SUCCESS + 6 SKIPPED + 0 FAILED`; `LSET` giữ nguyên `05:19:00Z`. | 29.37s | **PASS** |
| **E3** | Sửa rule DQ động & kiểm chứng 10 KPI + ngưỡng cảnh báo động trên `meta` | Sửa live `meta.dq_rule_config` (`DISTANCE_OUTLIER`: `100mi → 1mi → OFF → 100mi`) & `meta.kpi_definition` (`DQ_ISSUE_RATE`: `> 0.001` vs `> 0.99`) | View `stg_trips_flagged` phản ứng ngay không sửa code; cửa sổ ngày `dq_date_window` đúng cho `2021-01` & `2024-01`; 10/10 công thức KPI tính khớp trên Fact; bật/tắt cảnh báo đúng. | `DISTANCE_OUTLIER`: `0 → 3.126 → 0 → 0` dòng (`unusable`: `76 → 3.202 → 76 → 76`); `dq_date_window('2024-01-01') = [2023-12-31, 2024-02-01]`; 10/10 KPI hợp lệ (`TRIPS_GROSS=4.000`, `REVENUE_USABLE=88.628,51 > REVENUE_GROSS=87.905,06`); cảnh báo `0.001 → True`, `0.99 → False`. | 8.25s | **PASS** |
| **E4** | Giả lập cúp điện #1: **`docker kill` thật giữa Staging** & tự phục hồi | `2023-12` (`120.000` dòng, `batch_size=2.000`) chạy trên `up05-worker-kill-staging`; `docker kill` khi `PROCESSING` + `export_parquet_chunks = RUNNING`; sau đó chạy lại bằng `mage run` | Container chết `ExitCode = 137`; lần chạy sau tự rollback batch `PROCESSING`, đóng step `RUNNING` cũ thành `FAILED`, ngắt zombie PG backend, nạp lại đủ `120.000` dòng `PUBLISHED` (`Delta = 0`, `0` trùng, `0` Orphan FK). | Bắt chính xác `PROCESSING` + `STARTED` + `step_run_id=20 RUNNING` (`ExitCode=137`); `recover_stale_batches` rollback `571b4404-...`, đóng `step 20 → FAILED`, ngắt `1` zombie backend (`pid=15476`); nạp mới batch `a42c29ad-...` đạt `120.000` dòng `PUBLISHED`, `0` trùng, `0` Orphan FK, nâng `LSET`. | 146.49s | **PASS** |
| **E5** | Giả lập cúp điện #2: **`docker kill` thật sau khi ghi Fact / giữa Audit** & tự phục hồi | `2023-12` (`120.000` dòng) chạy trên `up05-worker-kill-fact`; `docker kill` khi `FACT_LOADED` (`120.000` dòng Fact chưa qua Audit) + `quality_audit_and_tests = RUNNING`; phục hồi qua `run_master_pipeline.py` | Container chết `ExitCode = 137`; lần chạy sau xóa sạch `120.000` dòng Fact & Staging bẩn theo `LoadBatchID`, đóng step `RUNNING`, nạp lại bằng `LoadBatchID` mới khớp `120.000` dòng (`Delta = 0`, `0` trùng, `0` Orphan FK). | Xác nhận `120.000` dòng Fact + `120.000` Staging bẩn (`eecda630-...`) + `step 35 RUNNING` (`ExitCode=137`); recovery xóa sạch batch cũ, nạp lại hoàn chỉnh với batch mới `bb0b01a9-...`, đúng `120.000` dòng duy nhất, `0` trùng, `0` Orphan FK, nâng `LSET`. | 222.44s | **PASS** |
| **E6** | Dữ liệu lỗi ép kiểu (Quarantine) & **Hard Gate Fail-Safe** | `2023-11` (`1.000` dòng hợp lệ + `2` lỗi `passenger_count`); xóa ép 1 dòng Fact trước Hard Gate (`999 != 1.000`), rồi chạy lại phục hồi qua `mage run` | Hard Gate raise `RuntimeError('HARD_GATE_FAILED: ...')`, ghi manifest & step = `FAILED`, nhả khóa watermark **không nâng `LSET`**, bảo toàn `124.000` dòng đã publish; chạy lại phục hồi thành `COMPLETED_WITH_QUARANTINE`. | Bắt đúng `HARD_GATE_FAILED: dbt test failed (exit=1); fact_rows(999) != staged_rows(1000); raw_rows(1002) != fact_rows(999) + quarantine_rows(2)`; manifest & step = `FAILED`, `LSET` giữ nguyên, `124.000` dòng cũ nguyên vẹn; chạy lại đạt `1.000` Fact + `2` Quarantine (`0` nhân đôi), tổng kho `125.000` Fact & `5` Quarantine. | 169.50s | **PASS** |
| **E7** | Kiểm chứng DB Monitor Views & hồi quy **Full Load 7-block Mage (UP03)** | Kiểm tra `meta.v_pipeline_monitor`, `meta.v_pipeline_run_summary` trên `dw_up05_e2e_test` + chạy trọn `scripts/test_up03.py` (`B1..B4`) | `0` step treo `RUNNING`; phản ánh đủ cả các run `SUCCESS` & `FAILED`; toàn bộ 4 kịch bản Full Load 7-block (`B1–B4`) PASS 100% không bị ảnh hưởng bởi bản vá UP04/UP05. | `v_pipeline_run_summary` ghi đủ `11` phiên chạy Master (`8 SUCCESS`, `3 FAILED` có kiểm soát từ E4/E5/E6, `0` treo `RUNNING`); `test_up03.py` in `ALL UP03 TESTS (B1..B4) PASSED 100%!`. | 186.86s | **PASS** |
| **REG** | Hồi quy **UP01** & xác minh an toàn **`DW_DB`** | `scripts/test_up01.py`, `postgres/verify_up01.sql` và truy vấn kiểm tra trạng thái vật lý trên `DW_DB` | `U1–U6` + Handoff PASS 100%; `DW_DB` nguyên vẹn 100% (`37` file, `13` ràng buộc đã validate gồm `11` FK, `LOGGED`, `0` step treo). | `U1–U6` + Handoff PASS 100%; `verify_up01.sql` PASS (`37` files, `111.835.256` raw rows); `DW_DB`: `completed_files=37`, `validated_constraints=13`, `validated_fks=11`, `stuck_running_steps=0`, `relpersistence='p'`. | ~15s | **PASS** |

---

## 4. Số liệu Bằng chứng Chi tiết phục vụ Viết Báo cáo (UP06)

### 4.1. Giám sát trực quan `meta.v_pipeline_monitor` — Phiên đa file E1 (`master_20261219T051725Z_a5f411`)

| Thứ tự | `block_uuid` | `status` | `rows_in` | `rows_out` | `quarantine_rows` | `duration_seconds` |
| :-: | :--- | :---: | ---: | ---: | ---: | ---: |
| 1 | `recover_stale_batches` | `SUCCESS` | 0 | 0 | — | 0.08s |
| 2 | `scan_parquet_manifest` | `SUCCESS` | 2 | 2 | — | 0.09s |
| 3 | `export_parquet_chunks` | `SUCCESS` | 4,003 | 4,003 | — | 3.56s |
| 4 | `dbt_staging_and_dims` | `SUCCESS` | — | — | — | 26.91s |
| 5 | `load_quarantine` | `SUCCESS` | — | 3 | 3 | 10.98s |
| 6 | `dbt_fact_incremental` | `SUCCESS` | — | 4,000 | — | 16.57s |
| 7 | `quality_audit_and_tests` | `SUCCESS` | 4,003 | 4,000 | 3 | 19.07s |
| 8 | `record_benchmark_metrics` | `SUCCESS` | 4,003 | 4,000 | 3 | 0.06s |

### 4.2. Kiểm chứng 10/10 công thức KPI trong `meta.kpi_definition` trên mẫu 4.000 chuyến (E3)

| `kpi_code` | Tên chỉ tiêu | Bộ lọc (`filter_spec`) | Giá trị đo trên `FactTaxiTrip` | Đơn vị |
| :--- | :--- | :--- | ---: | :--- |
| `TRIPS_GROSS` | Tổng chuyến | Toàn bộ Fact | `4,000` | chuyến |
| `REVENUE_GROSS` | Doanh thu gộp | Toàn bộ Fact | `87,905.06` | USD |
| `REVENUE_USABLE` | Doanh thu đủ điều kiện | `IsAmountUsable = TRUE` | `88,628.51` | USD |
| `AVG_FARE` | Cước trung bình mỗi chuyến | `IsAmountUsable = TRUE` | `15.34156` | USD/chuyến |
| `TIP_RATE` | Tỷ lệ tip | `IsAmountUsable = TRUE` & `IsElectronicTipObservable = TRUE` | `23.57%` (`0.235749`) | % |
| `AVG_DISTANCE` | Quãng đường trung bình | `IsDistanceUsable = TRUE` | `3.055133` | dặm/chuyến |
| `AVG_DURATION` | Thời gian trung bình | `IsTimeUsable = TRUE` | `16.031862` | phút/chuyến |
| `AVG_SPEED` | Tốc độ trung bình | `IsTimeUsable = TRUE` & `IsDistanceUsable = TRUE` | `11.374892` | mph |
| `AVG_PASSENGERS` | Số khách trung bình mỗi chuyến | `PassengerGroupKey <> 0` | `1.61519` | khách/chuyến |
| `DQ_ISSUE_RATE` | Tỷ lệ dòng có lỗi DQ | Toàn bộ Fact (`HasDQIssue`) | `2.60%` (`0.026`) | % |

> **Ghi chú đối chiếu logic tài chính:** Ngay cả trên tập mẫu 4.000 chuyến (`2021-01` + `2024-01`), `REVENUE_USABLE` (`$88,628.51`) lớn hơn `REVENUE_GROSS` (`$87,905.06`) `+723.45 USD` do bộ lọc `IsAmountUsable = TRUE` loại bỏ các giao dịch hoàn tiền/hủy mang giá trị âm, nhất quán với kết luận kiểm toán trên toàn bộ 36 tháng dữ liệu.

### 4.3. Tổng hợp 11 phiên chạy `master_etl_pipeline` trên `meta.v_pipeline_run_summary` (E7)

| `run_id` | Kịch bản | `run_status` | `block_steps` | `success` | `skipped` | `failed` | `running` | `total_rows_out` | `duration` |
| :--- | :--- | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `master_20261219T051725Z_a5f411` | E1 — Nạp 2 file cùng lúc | `SUCCESS` | 8 | 8 | 0 | 0 | 0 | 4,003 | 94.42s |
| `master_20261219T051922Z_2ba9a8` | E2 — Chạy lại lũy đẳng | `SUCCESS` | 8 | 2 | 6 | 0 | 0 | 0 | 2.30s |
| `master_scan_20261219T051950Z_7102c1` | E4 — Quét trước khi bị kill | `SUCCESS` | 2 | 2 | 0 | 0 | 0 | 1 | 0.15s |
| `master_1_20261219T051951Z_9b39e6` | E4 — Bị `docker kill` giữa Staging | `FAILED` | 1 | 0 | 0 | 1 | 0 | 0 | 13.94s |
| `master_20261219T052004Z_c1a040` | E4 — Phục hồi & nạp sạch `2023-12` | `SUCCESS` | 8 | 8 | 0 | 0 | 0 | 120,000 | 117.18s |
| `master_scan_20261219T052219Z_60b22d` | E5 — Quét trước khi bị kill | `SUCCESS` | 2 | 2 | 0 | 0 | 0 | 1 | 0.18s |
| `master_1_20261219T052220Z_2e0a05` | E5 — Bị `docker kill` sau nạp Fact | `FAILED` | 5 | 4 | 0 | 1 | 0 | 120,000 | 90.26s |
| `master_scan_20261219T052350Z_ffd5a9` | E5 — Recovery xóa `120.000` Fact bẩn | `SUCCESS` | 2 | 2 | 0 | 0 | 0 | 1 | 1.05s |
| `master_1_20261219T052351Z_baf2cf` | E5 — Nạp lại sạch `2023-12` | `SUCCESS` | 6 | 6 | 0 | 0 | 0 | 120,000 | 119.88s |
| `up05_hard_gate_fail_probe` | E6 — Ép lệch Fact kích hoạt Hard Gate | `FAILED` | 7 | 6 | 0 | 1 | 0 | 1,002 | 68.12s |
| `master_20261219T052723Z_2f9e4a` | E6 — Phục hồi sau Hard Gate fail | `SUCCESS` | 8 | 8 | 0 | 0 | 0 | 1,002 | 71.70s |

---

## 5. Cách Chạy lại Bộ Kiểm thử UP05

```powershell
# Chạy đầy đủ cả 7 kịch bản E1-E7 (tự khởi tạo và tự dọn dw_up05_e2e_test, không đụng DW_DB)
python -u scripts/test_up05_e2e.py

# Tùy chọn giữ lại dw_up05_e2e_test để chụp ảnh truy vấn SQL trên pgAdmin:
python -u scripts/test_up05_e2e.py --keep-db

# Chạy hồi quy riêng UP01 & kiểm tra DW_DB:
python -u scripts/test_up01.py
Get-Content -Raw postgres/verify_up01.sql | docker exec -i lab-postgres psql -U postgres -d DW_DB -v ON_ERROR_STOP=1
```
