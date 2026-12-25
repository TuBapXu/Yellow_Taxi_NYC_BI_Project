# Báo cáo xác thực Chatbox AI so với PostgreSQL (`DW_DB`)

- **Người thực hiện:** Kiều Đỗ Song Tinh (STINH)
- **Ngày kiểm thử:** 24/12/2026
- **Môi trường:** Docker Compose (`lab-web` :8000 kết nối `lab-postgres` / `DW_DB` ở chế độ `READ ONLY`)
- **Dữ liệu bằng chứng:** [chat_vs_db_results.csv](../../reports/chat_verify/chat_vs_db_results.csv) · [chat_vs_db_results.json](../../reports/chat_verify/chat_vs_db_results.json)
- **Script tái kiểm:** [verify_chat_vs_db.py](../../web_app/scripts/verify_chat_vs_db.py)

---

## 1. Tóm tắt kết quả

| Hạng mục kiểm thử | Kết quả | Ghi chú |
| --- | :---: | --- |
| Đối chiếu số liệu Chatbox vs `DW_DB` | **12 / 12 PASS** | Khớp chính xác **100%** (độ lệch **0,00%**) trên toàn bộ các dòng trả về |
| Chế độ mất API / không có LLM key | **PASS** | `Offline Fallback + SQL` tự động trả số thật từ `DW_DB` kèm SQL đối chứng |
| Kiểm tra streaming realtime (SSE) | **PASS** | `POST /api/chat/stream` trả HTTP `200`, đủ chuỗi event `status → token → done` |
| An toàn SQL chỉ đọc (`sql_guard`) | **6 / 6 BLOCKED** | Chặn `DELETE`, `DROP`, `UPDATE`, `INSERT`, `TRUNCATE` và multi-statement `;` |
| Bảo toàn kho dữ liệu 36 tháng | **PASS** | `mart.agg_trip_daily` = `108.870.632` chuyến, `meta.file_manifest` = `36/36 PUBLISHED` |
| Giới hạn độ dài file (`≤ 500` dòng) | **PASS** | 25/25 file trong `web_app/` đều ≤ 500 dòng (dài nhất `theme.css`: 364 dòng) |

---

## 2. Bảng so sánh câu trả lời Chatbox với DB thực tế (lệch 0%)

Mọi câu hỏi được chạy ở chế độ `force_offline=True` (mô phỏng mất API / không có key) và đối chiếu trực tiếp với truy vấn SQL chạy độc lập trên `DW_DB`:

| Mã | Câu hỏi kiểm thử | Truy vấn (`query_id`) | Chỉ số đối chiếu | Giá trị DB thật | Giá trị Chatbox | Độ lệch (%) | Khớp toàn bộ dòng | Thời gian (ms) | Kết luận |
| :---: | --- | --- | --- | ---: | ---: | ---: | :---: | ---: | :---: |
| `T01` | Tổng số chuyến và doanh thu toàn kho (36 tệp) là bao nhiêu? | `Q01_WAREHOUSE_TOTAL` | `total_trips` | `108.870.632` | `108.870.632` | `0,00%` | Có (1 dòng) | `70,9` | **PASS** |
| `T02` | Tổng số chuyến và doanh thu thuần giai đoạn 2021-2023? | `Q02_PERIOD_TOTAL` | `revenue_net_usd` | `2.571.171.264,54` | `2.571.171.264,54` | `0,00%` | Có (1 dòng) | `106,4` | **PASS** |
| `T03` | Số chuyến và doanh thu theo từng năm 2021-2023? | `Q03_BY_YEAR` | `total_trips` (2021) | `30.903.958` | `30.903.958` | `0,00%` | Có (3 dòng) | `108,6` | **PASS** |
| `T04` | So sánh doanh thu tháng 5/2023 và tháng 6/2023? | `Q04_COMPARE_MONTHS` | `revenue_net_usd` (T5/2023) | `102.566.426,05` | `102.566.426,05` | `0,00%` | Có (2 dòng) | `50,7` | **PASS** |
| `T05` | Chi tiết số chuyến và doanh thu tháng 3/2022? | `Q05_SINGLE_MONTH` | `total_trips` | `3.627.891` | `3.627.891` | `0,00%` | Có (1 dòng) | `44,3` | **PASS** |
| `T06` | Top 5 quận có số lượt đón cao nhất 2021-2023? | `Q06_TOP_BOROUGHS` | `total_trips` (#1) | `97.014.486` | `97.014.486` | `0,00%` | Có (5 dòng) | `66,2` | **PASS** |
| `T07` | Top 5 khu vực đón khách đông nhất? | `Q07_TOP_ZONES` | `total_trips` (#1) | `5.204.286` | `5.204.286` | `0,00%` | Có (5 dòng) | `728,6` | **PASS** |
| `T08` | Top 5 tuyến đón trả phổ biến nhất? | `Q08_TOP_ROUTES` | `total_trips` (#1) | `743.520` | `743.520` | `0,00%` | Có (5 dòng) | `5.342,1` | **PASS** |
| `T09` | Cơ cấu hình thức thanh toán và tỷ trọng thẻ tín dụng? | `Q09_PAYMENT_MIX` | `share_pct` (#1) | `75,71%` | `75,71%` | `0,00%` | Có (6 dòng) | `105,3` | **PASS** |
| `T10` | Tỷ lệ tip trung bình trên chuyến thẻ tín dụng là bao nhiêu? | `Q10_TIP_RATE` | `tip_rate_pct` | `22,83%` | `22,83%` | `0,00%` | Có (1 dòng) | `68,1` | **PASS** |
| `T11` | Tỷ lệ dữ liệu sạch và số chuyến gắn cờ DQ toàn kho? | `Q11_DQ_SUMMARY` | `dq_issue_trips` | `2.509.685` | `2.509.685` | `0,00%` | Có (1 dòng) | `52,9` | **PASS** |
| `T12` | Trạng thái nạp ETL hiện có bao nhiêu tệp PUBLISHED? | `Q12_ETL_STATUS` | `file_count` | `36` | `36` | `0,00%` | Có (1 dòng) | `10,8` | **PASS** |

> Ghi chú: Trong lần chạy kiểm thử đầu tiên, regex nhận diện năm đã bắt nhầm `2021` từ chuỗi `2021-2023` khiến `T02` và `T06` bị lệch (10/12 PASS). Sau khi bổ sung hàm `_extract_year_range()` trong [intent_fallback.py](../../web_app/app/services/intent_fallback.py), cả 12/12 câu hỏi đều khớp tuyệt đối (`0,00%`).

---

## 3. Kiểm tra an toàn SQL (`sql_guard.py`)

Tất cả câu lệnh không an toàn đều bị chặn **trước khi** chạm đến PostgreSQL. Ngoài ra, kết nối DB được khóa cứng ở mức session bằng `default_transaction_read_only=on`, `readonly=True` và `statement_timeout=15000ms`.

| Câu SQL thử nghiệm | Bị chặn? | Lý do |
| --- | :---: | --- |
| `DELETE FROM mart.agg_trip_daily` | **Có** | Chỉ cho phép truy vấn bắt đầu bằng SELECT hoặc WITH. |
| `DROP TABLE mart.agg_trip_daily` | **Có** | Chỉ cho phép truy vấn bắt đầu bằng SELECT hoặc WITH. |
| `UPDATE meta.dq_rule_config SET is_active = false` | **Có** | Chỉ cho phép truy vấn bắt đầu bằng SELECT hoặc WITH. |
| `INSERT INTO meta.kpi_definition (kpi_code) VALUES ('X')` | **Có** | Chỉ cho phép truy vấn bắt đầu bằng SELECT hoặc WITH. |
| `TRUNCATE TABLE dds."FactTaxiTrip"` | **Có** | Chỉ cho phép truy vấn bắt đầu bằng SELECT hoặc WITH. |
| `SELECT 1; DROP TABLE mart.dim_zone` | **Có** | Chỉ cho phép một câu truy vấn SQL duy nhất. |

---

## 4. Cách chạy lại kiểm thử

```powershell
# Khởi động khung web chung (nếu chưa chạy)
docker compose up -d --build web

# Chạy bộ kiểm thử tự động 12 câu hỏi vs DB + 6 test sql_guard
docker exec lab-web python /app/scripts/verify_chat_vs_db.py /tmp/chat_verify
```
