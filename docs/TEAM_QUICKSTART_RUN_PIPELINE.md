# Hướng dẫn Chạy Pipeline Đồng nhất cho Cả Nhóm (NYC Yellow Taxi DWH)

> Áp dụng cho bản hoàn thiện trên nhánh **`main`** *(đã gộp từ `feat/up05-e2e-integration-tests`: BI Mart `A1–A7`, khóa chính `TripKey BIGINT`, tối ưu tốc độ Full Load / Incremental và tự động đồng bộ 2 trigger chuẩn)*.

---

## 0. Điều kiện trước khi chạy
- Đã bật **Docker Desktop**; phân vùng lưu Docker còn trống tối thiểu **45 GB**.
- Thư mục dữ liệu gốc `Data/Yellow_Taxi_Trip` (`2021`, `2022`, `2023` đủ 36 tệp Parquet + zone lookup/shapefile) đặt đúng đường dẫn tương đối `../../Data` so với thư mục chứa `compose.yaml`.
- Không chạy song song 2 pipeline cùng lúc; luôn đợi đợt trước `Completed` hẳn rồi mới chạy đợt kế tiếp (với trigger lịch `monthly_incremental_sync`, bấm `Enable trigger` để mở sáng nút `Run@once`, chạy xong có thể bấm `Pause trigger`).

---

## 1. Kéo code mới, khởi tạo sạch DB/Mage & xác nhận 2 Trigger sẵn có

Mở PowerShell tại thư mục chứa `compose.yaml` và chạy lần lượt:

```powershell
git fetch origin
git checkout main
git pull origin main
if (-not (Test-Path .env)) { Copy-Item .env.example .env }

# Xóa sạch volume DB cũ và lịch sử/trigger Mage cũ để mọi máy bắt đầu giống hệt nhau từ lượt số 1
docker compose down -v
Remove-Item -Recurse -Force mage_data -ErrorAction SilentlyContinue

# Dựng lại container (tự chạy DDL 01..07 và tự đồng bộ 2 trigger chuẩn vào Mage)
docker compose up -d --build

# Chờ Mage khởi tạo xong và xác nhận chắc chắn 2 trigger đã sẵn sàng trong SQLite
docker exec lab-mage python3 /home/src/scripts/sync_mage_triggers.py --wait --clean
```

Khi terminal in ra **`[TRIGGER SYNC OK] Hiện có 2 trigger trong Mage`** (`initial_full_load` và `monthly_incremental_sync`), mở **http://localhost:6789** (bấm `Ctrl + F5`; nếu Mage hỏi đăng nhập lần đầu, dùng tài khoản mặc định `admin@admin.com` / `admin`):
- **`initial_backfill_pipeline`** (8 blocks) → Triggers → có sẵn **`initial_full_load`** (`inactive`)
- **`master_etl_pipeline`** (9 blocks) → Triggers → có sẵn **`monthly_incremental_sync`** (`inactive`)

*(Nếu bạn không muốn xóa dữ liệu/lịch sử Mage mà chỉ thiếu trigger, chỉ cần chạy 1 lệnh `docker exec lab-mage python3 /home/src/scripts/sync_mage_triggers.py --clean` rồi `Ctrl + F5`.)*

---

## 2. Thứ tự chạy chuẩn (3 đợt → đủ 36 tháng `2021-01` đến `2023-12`)

| Đợt | Pipeline | Trigger | Thiết lập biến | Thao tác | Mốc kết quả chuẩn |
| :---: | :--- | :--- | :--- | :---: | :--- |
| **1** | `initial_backfill_pipeline` | `initial_full_load` | Giữ nguyên mặc định (`max_files: 34`) | Bấm **`Run once`** | **102.154.350** dòng (`2021-01..2023-10`), `0` quarantine |
| **2** | `master_etl_pipeline` | `monthly_incremental_sync` | Giữ nguyên mặc định (`yellow_tripdata_2023-11.parquet`) | Bấm **`Enable trigger`** → **`Run@once`** | Cộng **3.339.715** → tổng **105.494.065** dòng |
| **3** | `master_etl_pipeline` | `monthly_incremental_sync` | Bấm **Edit trigger** → đổi `file_pattern` sang `yellow_tripdata_2023-12.parquet` → **Save** | Bấm **`Run@once`** | Cộng **3.376.567** → tổng **108.870.632** dòng (đủ 36 tháng) |

> **Lưu ý:** Nếu chỉ muốn dựng nhanh đủ 36 tháng trong 1 lần, ở **Đợt 1** sửa `max_files: 36` → **Save** → bấm **`Run once`**. Luôn đợi toàn bộ block của đợt trước chuyển xanh (`Completed`) rồi mới chạy đợt tiếp theo.

---

## 3. Đối chiếu nhanh trên pgAdmin 4 (chốt khớp 100% giữa các máy)

```sql
-- 1. Kiểm tra chính xác bảng Fact & dải khóa TripKey BIGINT
SELECT COUNT("SourceFileID") AS fact_rows,
       MIN("TripKey") AS min_tripkey,
       MAX("TripKey") AS max_tripkey
FROM dds."FactTaxiTrip";

-- 2. Kiểm tra đối soát tầng BI Mart (nguồn Import trực tiếp vào Power BI)
SELECT SUM(trip_count) AS mart_trips,
       ROUND(SUM(revenue_gross), 2) AS mart_revenue_usd
FROM mart.agg_trip_daily;
```

**Mốc khớp chuẩn đủ 36 tháng:** `fact_rows` = `mart_trips` = **`108,870,632`** | `TripKey`: **`202101000000001`** → **`202312003376567`** | `mart_revenue_usd` = **`2,558,482,028.00`**.

---

## 4. Xử lý nhanh nếu gặp sự cố
- **Tắt máy / cúp điện giữa chừng:** Chạy `docker compose up -d`, vào lại đúng trigger đang chạy dở và bấm **`Run once`** — cả 2 pipeline tự phục hồi (`auto-heal` / `checkpoint resume`), không gây trùng dòng.
- **Kết nối Power BI:** Chỉ Import **5 bảng/view chiều + 7 bảng tổng hợp** trong schema **`mart`** (~240 MB cho 36 tháng), không Import trực tiếp `dds."FactTaxiTrip"`.
