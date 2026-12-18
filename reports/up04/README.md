# BÁO CÁO BÀN GIAO TASK UP04 — NÂNG CẤP CHỊU LỖI & HARD GATE CHO MASTER_ETL_PIPELINE

- **Nhánh Git:** `feat/up04-master-etl-resilience`
- **Phạm vi:** Nâng cấp `master_etl_pipeline` và CLI runner hỗ trợ tự phục hồi batch treo sau sự cố, chạy trọn chu trình nhiều file (>2 file/đợt), siết chặt Hard Gate dừng đỏ thật và chỉ chốt `PUBLISHED` + nâng `LSET` ở block cuối.

## 1. Các thay đổi mã nguồn chính
| Tệp | Thay đổi triển khai |
| :--- | :--- |
| `lab_project/utils/master_recovery.py` | Thêm mới `recover_stale_master_batches()`: quét các file treo ở `PROCESSING`/`STAGED`/`FACT_LOADED`/`AUDITED`, rollback dữ liệu dở dang theo `current_batch_id` & `source_file_name` trên Staging, Quarantine, Fact và reset về `PENDING`. |
| `lab_project/data_loaders/scan_parquet_manifest.py` | Tích hợp `open_watermark_run()` và gọi tự động `recover_stale_master_batches()` trước khi quét manifest. |
| `lab_project/data_exporters/export_parquet_chunks.py` | Đưa `TRUNCATE staging.raw_yellow_trips` ra ngoài vòng lặp file (hỗ trợ >2 file/đợt); chỉ cập nhật trạng thái `STAGED` (bỏ chốt sớm `SUCCESS`), ghi log `meta.pipeline_step_run`. |
| `lab_project/transformers/dbt_fact_incremental.py` | Đồng bộ `fact_rows` và chuyển `load_status = 'FACT_LOADED'`, ghi log `meta.pipeline_step_run`. |
| `lab_project/transformers/quality_audit_and_tests.py` | Siết chặt **Hard Gate**: đối soát đúng phạm vi `active_files` (Raw = Fact + Quarantine, Fact = Staged, `orphaned_fks = 0`, `dbt test` pass). Fail thì set `FAILED`, gọi `release_watermark_run()` (không nâng `LSET`) và `raise RuntimeError`. Pass thì chuyển `AUDITED`. |
| `lab_project/data_exporters/record_benchmark_metrics.py` | Chỉ chốt `AUDITED -> PUBLISHED` và gọi `complete_watermark_run()` nâng `LSET` ở block cuối cùng sau khi Hard Gate PASS. |
| `scripts/run_master_pipeline.py` | Nâng cấp CLI hỗ trợ `--all-pending`, `--max-files`, chạy trọn chu trình độc lập từng tệp. |

## 2. Kết quả kiểm chứng nghiệm thu
| STT | Kịch bản kiểm thử | Kết quả thực tế | Trạng thái |
| :-: | :--- | :--- | :-: |
| 1 | Chu trình đa file (`--all-pending --max-files 3`) & chốt `LSET` | Xếp hàng 3 tệp (`2022-11`, `2023-01`, `2023-02`); hoàn tất trọn chu trình `yellow_tripdata_2022-11.parquet` (3.252.717 dòng) → `PUBLISHED`, nâng `LSET = 2026-12-18 06:31:23.750735+00` (`last_success_run_id = master_1_20261218T055300Z_66d589`), chuyển tiếp an toàn sang tệp 2 (`2023-01`, 3.066.766 dòng). | PASS |
| 2 | Tự phục hồi Crash Recovery (`PROCESSING` / `STAGED`) | `recover_stale_master_batches('test_up04_recovery')` tự động rollback 2 tệp treo về `PENDING`: `yellow_tripdata_2023-01.parquet` (`STAGED`, batch `2c3a1e0f-c70b-4511-9696-173e8532b65d`) và `yellow_tripdata_2023-03.parquet` (`PROCESSING`, batch `up04-crash-test-001`). | PASS |
| 3 | Hard Gate dừng đỏ thật & giữ nguyên `LSET` | Test trên `yellow_tripdata_2023-03.parquet`: `dbt test` bắt lỗi `assert_fact_reconciles_with_stg` (49 PASS / 1 ERROR), ném `RuntimeError: HARD_GATE_FAILED: dbt test failed (exit=1); fact_rows(0) != staged_rows(1); raw_rows(1) != fact_rows(0) + quarantine_rows(0)`. File chuyển `FAILED`, `cet = NULL`, `active_run_id = NULL`, `LSET` giữ nguyên `2026-12-18 06:31:23.750735+00`. | PASS |
| 4 | Ghi log tiến độ `meta.pipeline_step_run` | Ghi nhận đầy đủ trạng thái `RUNNING`/`SUCCESS`/`FAILED`, `rows_in`, `rows_out` cho từng block trên CSDL. | PASS |

## 3. Hiện trạng DWH sau bàn giao UP04
- Tổng số tệp hoàn tất: **24/36** tệp (23 `SUCCESS`, 1 `PUBLISHED`), còn **12** tệp `PENDING` (dữ liệu test `2023-03` đã dọn sạch về `PENDING`).
- `meta.etl_watermark` (`master_etl_pipeline`): `lset = 2026-12-18 06:31:23.750735+00`, `cet = NULL`, `active_run_id = NULL`.
- Sẵn sàng chuyển sang **UP05** (Kiểm thử tích hợp End-to-End).
