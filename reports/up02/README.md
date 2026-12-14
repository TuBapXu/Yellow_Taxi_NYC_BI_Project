# UP02 — Rule DQ đọc từ metadata và quarantine tự động (nbinh, 14/12/2026)

## Đã làm
- `macros/dq_rule_config.sql` (mới): mỗi file 1 dòng rule lấy từ `meta.dq_rule_config` theo tháng trong tên file.
- `macros/dq_rules.sql`, `stg_trips_flagged.sql`: ngưỡng, cửa sổ ngày, bật/tắt, phiên bản rule đều đọc từ cấu hình.
- Bỏ var `dq_date_domain_*`, `dq_rule_version`; thêm `dq_mock_file_month` (chỉ cho seed mock).
- Block mới `load_quarantine` trong `master_etl_pipeline` (sau staging/dims, trước Fact), gọi `refresh_quarantine_for_staged_files`; ghi `meta.file_manifest.quarantine_rows`. `run_master_pipeline.py`, `run_bulk_pipeline.py` cũng dùng.
- 3 test mới: `assert_dq_window_matches_meta`, `assert_dq_rule_config_ready`, `assert_quarantine_matches_rejects`; test cửa sổ ngày viết lại (15 ca, gồm 01/2024 và 02/2024).

## Kết quả kiểm chứng (DB thử riêng, không đụng DB 36 tháng)
| Kiểm tra | Kết quả |
|---|---|
| So từng dòng trước/sau refactor, 2021-01 + 2023-12 (4.746.336 dòng) | 0 dòng khác |
| Thời gian dựng bảng flagged trên 4,75 triệu dòng | 40,0s → 40,4s |
| Đổi ngưỡng cự ly / tiền / thời lượng / số khách, tắt rule trong bảng | cờ đổi theo ngay, không build lại view |
| Tắt cấu hình `DATE_OUT_OF_DOMAIN` | truy vấn báo lỗi rõ, không âm thầm bỏ cờ |
| Master chạy trong Mage, mẫu 5.000 dòng có 4 dòng lỗi cố ý, chạy 2 lần | đúng 4 dòng quarantine, không nhân đôi, quarantine file khác giữ nguyên, Fact 4.996 |
| `dbt test` singular + FactTaxiTrip sau lần chạy trên | 50/50 PASS |
| Bulk pipeline, 2021-01 đầy đủ | Fact 1.369.769 dòng, 32.136 cờ (khớp DB hiện có) |
| `dbt test` chế độ mock (146 test) | 141 PASS, 1 WARN (có chủ ý), 4 FAIL có sẵn từ trước |
| `scripts/test_up01.py` | PASS toàn bộ |

4 test FAIL: `not_null` trên cận của `DimDistanceBand`, `DimPassengerGroup` (dòng key 0 để NULL). Chạy code chưa sửa cũng FAIL y hệt, không thuộc UP02.

## Nghiệm thu 01/2024 (file gốc TLC, chạy đủ Master pipeline trên DB thử)
| Chỉ số | Kết quả |
|---|---|
| Footer / staging / Fact | 2.964.624 / 2.964.624 / 2.964.624 |
| Quarantine | 0 dòng |
| `DATE_OUT_OF_DOMAIN` | **đúng 6** (trước UP02: 2.884.020) |
| `HasDQIssue` | 94.828 |
| `QualityRuleVersion` | `v1.2` |
| `dbt test` singular + FactTaxiTrip | 50/50 PASS |

6 dòng còn cờ: 2 chuyến ngày 31/12/2002, 3 chuyến ngày 01/01/2009, 1 chuyến đón 31/01/2024 trả 02/02/2024.

## Chưa làm
- DB chính trên máy chưa chạy `02_metadata_upgrade.sql`. **Phải chạy file này trước khi dùng code UP02**, nếu không view flagged báo thiếu `meta.dq_rule_config`.

## Lưu ý cho người làm tiếp
- Master chưa ghi `meta.file_manifest.fact_rows` (vẫn 0 sau khi nạp). Có từ trước UP02, thuộc phần UP03/UP04.
- UP04 (Tinh) cũng sửa `master_etl_pipeline`: giữ block `load_quarantine` giữa staging và Fact.
- Fact đã nạp không tự đổi cờ khi đổi cấu hình; phải nạp lại file đó.
