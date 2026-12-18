# UP03 — Refactor Full Load `initial_backfill_pipeline` 7 blocks trực quan & View `meta.v_pipeline_monitor` (ttu, 17/12/2026)

## 1. Đã triển khai

- **SQL View giám sát trên CSDL (`postgres/init/03_pipeline_monitor_view.sql`):**
  - `meta.v_pipeline_monitor`: hiển thị trực quan từng bước cấp `BLOCK` và cấp `FILE` (`pipeline_name`, `run_id`, `block_uuid`, `scope_type`, `attempt_no`, `status`, `file_name`, `manifest_status`, `duration_seconds`, `rows_in`, `rows_out`, `quarantine_rows`, `throughput_rows_per_sec`, `error_message`, `details`, kèm `pipeline_lset`/`pipeline_cet`).
  - `meta.v_pipeline_run_summary`: tổng hợp trạng thái, số bước `SUCCESS`/`SKIPPED`/`FAILED`, tổng dòng vào/ra/quarantine và tổng thời gian theo từng `run_id` (tính theo lần thử `attempt_no` mới nhất của mỗi bước).
- **Lớp tiện ích dùng chung (`lab_project/utils/`):**
  - `step_tracker.py`: context manager `track_step` ghi `RUNNING → SUCCESS / SKIPPED / FAILED` vào `meta.pipeline_step_run` (tự tăng `attempt_no`, giữ đầy đủ ràng buộc UP01) và quản lý `meta.etl_watermark` (`open_watermark_run`, `complete_watermark_run`, `release_watermark_run`) — sẵn sàng cho UP04 tái sử dụng trên `master_etl_pipeline`.
  - `backfill_core.py`: lõi Safe-LOGGED Bulk dùng chung (giữ `FactTaxiTrip` ở chế độ `LOGGED`, chỉ `staging` là `UNLOGGED`, gỡ/khôi phục động mọi FK hoa/thường và validate các FK `NOT VALID`, dùng macro UP02 `refresh_quarantine_for_staged_files`, Handover Gate động không hard-code `36`/`108.870.632`).
- **DAG 7 blocks chạy thật trên Mage UI (`lab_project/pipelines/initial_backfill_pipeline/`):**
  1. `backfill_prepare` (Data Loader)
  2. `backfill_scan_plan` (Transformer)
  3. `backfill_prepare_bulk` (Transformer — mới)
  4. `backfill_execute_bulk` (Transformer — chạy thật vòng nạp từng file + ghi vết cấp `FILE`)
  5. `backfill_rebuild_indexes_fks` (Transformer — mới, có auto-heal khi phát hiện thiếu index/FK từ lần crash trước)
  6. `backfill_handover_gate` (Transformer — đối soát động từng file, chốt `PUBLISHED`/`COMPLETED_WITH_QUARANTINE` & cập nhật `lset`)
  7. `backfill_publish_summary` (Data Exporter — tổng hợp động từ CSDL + `meta.v_pipeline_monitor`)
- **Tương thích manifest UP01 (`lab_project/data_loaders/scan_parquet_manifest.py`):** nhận diện các trạng thái đã hoàn tất `SUCCESS`, `PUBLISHED`, `COMPLETED_WITH_QUARANTINE` và trả kèm `file_id`.
- **Script kiểm thử tự động (`scripts/test_up03.py`):** chạy thật `mage run lab_project initial_backfill_pipeline` trên DB thử nghiệm độc lập `dw_up03_test` (không chạm `DW_DB`).

## 2. Kết quả kiểm chứng (17/12/2026)

| Kịch bản | Kết quả | Chi tiết |
| :--- | :---: | :--- |
| **B1** — Full Load thật 7 blocks qua `mage run` (2 file mẫu: `2021-01` v1 2.000 dòng + `2024-01` v2 2.003 dòng gồm 3 lỗi ép kiểu) | **PASS** | Fact = `4.000` (`2.000 + 2.000`), Quarantine = `3`, `DATE_OUT_OF_DOMAIN = 0` trên `2024-01`; `file_manifest` chốt `PUBLISHED` & `COMPLETED_WITH_QUARANTINE`; `v_pipeline_monitor` có đủ `7 BLOCK + 2 FILE` đều `SUCCESS`; `etl_watermark` cập nhật `lset` và xóa `cet`/`active_run_id`. |
| **B2** — Chạy lại lần 2 (`mage run`, Idempotency / Resume-Skip) | **PASS** | `backfill_prepare_bulk`, `backfill_execute_bulk`, `backfill_rebuild_indexes_fks` đều `SKIPPED` (không gỡ index vô ích); `backfill_handover_gate` `SUCCESS`; `Delta = 0` (`4.000` Fact, `3` Quarantine); `v_pipeline_run_summary` hiển thị `total_rows_out = 4000`, `20.93s`. |
| **B3** — Giả lập crash sau `backfill_prepare_bulk` (mất 11 FKs, PK, Unique, 12 Indexes) rồi chạy lại `mage run` | **PASS** | `backfill_rebuild_indexes_fks` tự phát hiện (`auto_healed = true`) và khôi phục đủ `14` indexes + `11` FKs (`convalidated = true`); Handover Gate PASS. |
| **B4** — Ép Handover Gate FAIL (`allow_quarantine=False`) rồi retry cùng `run_id` | **PASS** | Lần 1 ghi `FAILED` + `error_message` + giải phóng `active_run_id` không tăng `lset`; lần 2 ghi `attempt_no = 2`, `status = 'SUCCESS'`; `v_pipeline_run_summary` gộp theo lần thử mới nhất cho `run_status = 'SUCCESS'`. |
| **Hồi quy UP01 & `DW_DB`** | **PASS** | `03_pipeline_monitor_view.sql` chạy thành công trên `DW_DB` (lũy đẳng 2 lần); `postgres/verify_up01.sql` PASS; `scripts/test_up01.py` U1–U6 + Handoff PASS; 43/43 file Python biên dịch sạch với `-W error::SyntaxWarning`. |

### Trích xuất thực tế `meta.v_pipeline_monitor` (Phiên B1)

| `block_uuid` | `scope_type` | `status` | `file_name` | `duration_seconds` | `rows_in` | `rows_out` | `quarantine_rows` |
| :--- | :---: | :---: | :--- | ---: | ---: | ---: | ---: |
| `backfill_prepare` | `BLOCK` | `SUCCESS` | — | 49.54s | — | — | — |
| `backfill_scan_plan` | `BLOCK` | `SUCCESS` | — | 0.24s | 4,003 | 4,003 | — |
| `backfill_prepare_bulk` | `BLOCK` | `SUCCESS` | — | 0.08s | 4,003 | — | — |
| `backfill_execute_bulk` | `BLOCK` | `SUCCESS` | — | 66.29s | 4,003 | 4,000 | 3 |
| `backfill_execute_bulk` | `FILE` | `SUCCESS` | `yellow_tripdata_2021-01.parquet` | 24.39s | 2,000 | 2,000 | 0 |
| `backfill_execute_bulk` | `FILE` | `SUCCESS` | `yellow_tripdata_2024-01.parquet` | 41.68s | 2,003 | 2,000 | 3 |
| `backfill_rebuild_indexes_fks` | `BLOCK` | `SUCCESS` | — | 0.00s | 4,000 | — | — |
| `backfill_handover_gate` | `BLOCK` | `SUCCESS` | — | 0.09s | 4,003 | 4,000 | 3 |
| `backfill_publish_summary` | `BLOCK` | `SUCCESS` | — | 0.06s | 4,003 | 4,000 | 3 |

## 3. Cách chạy lại & lưu ý cho UP04 (STINH)

- **Chạy kiểm thử UP03 trên DB độc lập:** `docker exec lab-mage python -u /home/src/scripts/test_up03.py`
- **Cài view giám sát trên DB có sẵn:**
  ```powershell
  Get-Content -Raw -Encoding utf8 postgres/init/03_pipeline_monitor_view.sql | docker compose exec -T postgres psql -X -v ON_ERROR_STOP=1 -U postgres -d DW_DB
  ```
- **Truy vấn giám sát trực quan:**
  ```sql
  SELECT * FROM meta.v_pipeline_monitor;
  SELECT * FROM meta.v_pipeline_run_summary;
  ```
- **Lưu ý cho UP04 (`master_etl_pipeline`):** STINH có thể import trực tiếp `track_step`, `resolve_run_id`, `open_watermark_run`, `complete_watermark_run`, `release_watermark_run` từ `lab_project.utils.step_tracker` để toàn bộ block của Master hiển thị đồng nhất trên cùng 2 view `meta.v_pipeline_monitor` và `meta.v_pipeline_run_summary`.
