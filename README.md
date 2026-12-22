# NYC Yellow Taxi — Kho Dữ Liệu & Nền Tảng BI (2021–2023)

![PostgreSQL](https://img.shields.io/badge/PostgreSQL_16_+_PostGIS_3.4-336791?style=flat-square&logo=postgresql&logoColor=white)
![dbt Core](https://img.shields.io/badge/dbt_Core-1.8.0-FF694B?style=flat-square&logo=dbt&logoColor=white)
![Mage AI](https://img.shields.io/badge/Mage_AI-Orchestration-6B4FBB?style=flat-square)
![PyArrow](https://img.shields.io/badge/PyArrow-16.1.0-007396?style=flat-square)
![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?style=flat-square&logo=docker&logoColor=white)
![Power BI](https://img.shields.io/badge/Power_BI-Ready_(265_MB_Mart)-F2C811?style=flat-square&logo=powerbi&logoColor=black)

> **Hệ thống Kho Dữ Liệu (Data Warehouse) và Đường ống ETL hoàn chỉnh cho dữ liệu hành trình NYC Yellow Taxi giai đoạn 2021–2023 (`108.870.632` chuyến xe, 36 tháng)** — đồ án môn **CSC12107: Hệ thống thông tin phục vụ trí tuệ kinh doanh (FIT – HCMUS, Nhóm 09)**.

Dự án xây dựng nền tảng dữ liệu đầu-cuối (end-to-end) tự chủ hoàn toàn trên Docker, bao phủ từ thu nạp tệp Parquet đa cấu trúc, quản trị siêu dữ liệu & vân tay `SHA-256`, kiểm soát chất lượng dữ liệu động 2 tầng, mô hình hóa Lược đồ hình sao (Star Schema + PostGIS), đến tầng tổng hợp báo cáo `BI Mart` siêu gọn phục vụ trực quan hóa Power BI mượt mà ngay trên máy tính cá nhân.

---

## 1. Kết Quả Nghiệm Thu & Thành Quả Tối Ưu Kỹ Thuật

### 1.1. Quy mô dữ liệu thật đã nạp và đối soát (36/36 tháng: 01/2021 – 12/2023)

Toàn bộ dữ liệu thật được nghiệm thu qua 2 đợt chạy thực tế: **Đợt 1 — Nạp lần đầu 34 tháng** (`mage_run_1`: `102.154.350` dòng) và **Đợt 2 — Nạp gia tăng 2 tháng cuối 2023** (`mage_run_2`: tháng 11, `mage_run_3`: tháng 12, bổ sung `6.716.282` dòng), đối chiếu chính xác tuyệt đối 3 chiều (**Tệp gốc trên đĩa = Sổ quản lý `meta` = Bảng chi tiết `Fact` = 7/7 bảng tổng hợp `Mart`**):

| Chỉ tiêu nghiệm thu toàn kho (2021–2023) | Giá trị đo thực tế | Trạng thái đối soát |
| --- | ---: | :---: |
| Số tệp nguồn Parquet đã công bố (`PUBLISHED`) | **36 / 36 tệp** (`1,61 GB` nén gốc) | Khớp 100% |
| Tổng số chuyến xe trong `dds."FactTaxiTrip"` | **108.870.632 chuyến** (`0` dòng thất thoát) | Khớp 100% |
| Bản ghi bị cách ly lỗi ép kiểu (`staging.quarantine`) | **0 dòng** *(26 quy tắc DQ; 4 nhóm lỗi cast)* | Khớp 100% |
| Bản ghi gắn cờ bất thường nghiệp vụ (`HasDQIssue`) | **2.509.685 chuyến** (`2,31%` — sạch `97,69%`) | Đã tách cờ KPI |
| Tổng doanh thu nguồn (`SUM(TotalAmount)`) | **2.558.482.028,00 USD** | Lệch `0,00 USD` |
| Tổng doanh thu hợp lệ (`IsAmountUsable = true`) | **2.571.195.047,14 USD** *(loại tiền âm/hoàn tiền)* | Lệch `0,00 USD` |
| Cấu trúc vật lý bảng chi tiết `dds."FactTaxiTrip"` | **33 cột · khóa `BIGINT` · 3 chỉ mục · 12 ràng buộc** | `0` khóa ngoại mồ côi |
| Dung lượng lưu trữ `dds."FactTaxiTrip"` (36 tháng) | **22 GB** (`18 GB` bảng + `3.837 MB` chỉ mục) | Gọn hơn ~3× bản cũ |
| Tầng tổng hợp báo cáo `mart` (`5` chiều + `7` bảng `A1–A7`) | **265 MB** *(nhẹ hơn **85×** so với Fact)* | 7/7 bảng khớp 100% |
| Mô hình & Kiểm thử tự động `dbt` | **26 models · 176 data tests · 8 seeds** | Đạt 100% |

### 1.2. So sánh hiệu năng trước và sau tối ưu hóa kiến trúc

| Hạng mục kỹ thuật | Phiên bản ban đầu (v1.2) | Phiên bản hoàn thiện (v2.0) | Mức cải thiện |
| --- | --- | --- | --- |
| **Dung lượng bảng Fact (36 tháng)** | `~63 GB` (40 cột, 14 chỉ mục, khóa MD5 `CHAR(32)`) | **`22 GB`** (33 cột, 3 chỉ mục, khóa `BIGINT` tăng dần) | **Giảm 65% (~3× gọn hơn)** |
| **Chỉ mục khóa chính (`TripKey`)** | `~6,2 GB` (chèn ngẫu nhiên B-Tree) | **`2.402 MB`** (`YYYYMM × 10⁹ + row_num` nối cuối) | **Giảm >60% dung lượng** |
| **Cổng nghiệm thu Full Load (34 tệp)** | `94,63 phút` (68 lượt quét rời theo từng tệp) | **`81,8 giây`** (`1,36 phút`, gộp 1 lượt `GROUP BY`) | **Nhanh hơn ~70×** |
| **Nạp gia tăng hàng tháng (~3,37M dòng)** | `~150–180 phút` (chèn MD5 + full scan) | **`42,3 phút`** (Fact `10,5p`, kiểm toán `3,0p`, Mart `22,5p`) | **Nhanh hơn 3,5–4×** |
| **Tầng đệm lưu trữ thô (`staging`)** | `~35–40 GB` nếu tích lũy 36 tháng chuỗi thô | **Vùng đệm tạm (`975 MB`) + Kho 36 Parquet chỉ đọc (`1,61 GB`)** | **Tiết kiệm >30 GB đĩa** |
| **Dữ liệu nhập vào Power BI** | Quét trực tiếp `22 GB` / `108,87M` dòng | **Tầng `mart` cộng được chỉ `265 MB` (`A1–A7`)** | **Nhẹ hơn 85×** |

---

## 2. Kiến Trúc Tổng Thể & Luồng Dữ Liệu

```mermaid
flowchart TD
    SRC["Nguồn dữ liệu gốc (Read-Only Archive)<br/>36 tệp Parquet (1,61 GB) + Taxi Zone Shapefile & CSV"]

    META["Tầng Quản trị (meta)<br/>file_manifest (SHA-256) · batch_log · etl_watermark<br/>dq_rule_config (26 rules) · kpi_definition (10 KPIs) · pipeline_step_run"]

    STG["Tầng Đệm & Làm sạch (staging)<br/>raw_yellow_trips (Vùng đệm tạm theo lô 100k)<br/>stg_yellow_trips_typed → quarantine (lỗi ép kiểu)<br/>stg_yellow_trips → stg_trips_flagged (3 cờ DQ)"]

    DDS["Tầng Kho Lõi — Single DDS (dds)<br/>8 Bảng chiều Incremental (DimDate, DimTime, DimZone PostGIS...)<br/>FactTaxiTrip (33 cột · TripKey BIGINT · 108,87M dòng · 22 GB)"]

    MART["Tầng Báo cáo Tổng hợp (mart — 265 MB)<br/>5 Bảng/View Chiều (dim_date, dim_month, dim_hour, dim_zone, dim_route)<br/>7 Bảng Tổng hợp Cộng được (A1–A7: daily, hourly, zone, rhythm, profile, route, payment)"]

    PBI["Power BI Desktop / Service<br/>Import toàn bộ tầng mart vào RAM · Đọc trực tiếp PostGIS"]

    SRC -->|Quét SHA-256 & hợp nhất 2 schema| META
    SRC -->|Đọc theo chunk 100.000 dòng| STG
    META -.->|Cấp quy tắc DQ động & theo dõi tiến độ| STG
    STG -->|Nạp Bulk / Hybrid Incremental APPEND & ROW_MERGE| DDS
    DDS -->|Cổng cứng đối soát & kiểm thử dbt| META
    DDS -->|Tổng hợp gia tăng theo dải PK BIGINT| MART
    MART --> PBI
```

### Các thiết kế kỹ thuật trọng tâm

1. **Khóa chính `BIGINT` tăng dần tất định (`YYYYMM × 10⁹ + source_row_number`):**
   - Ví dụ dòng 1 tháng 01/2021 mang khóa `202101000000001`, dòng cuối tháng 12/2023 mang khóa `202312003376567`.
   - Loại bỏ hoàn toàn hiện tượng phân mảnh cây B-Tree khi chèn ngẫu nhiên chuỗi băm MD5 và cho phép mọi truy vấn lọc/đối soát theo tháng sử dụng **PK Range Index Scan** thay vì quét toàn bảng hơn 108 triệu dòng.
2. **Chiến lược Nạp gia tăng Lai (`fact_hybrid_merge`):**
   - Tự động phân nhánh theo `SourceFileID` và `SHA-256`: **tháng mới** thực hiện `APPEND` thuần nối cuối cực nhanh; **tệp cũ có chỉnh sửa nội dung** tự động chuyển sang `ROW_MERGE` trong đúng dải khóa chính của tệp đó — chỉ `UPDATE` dòng thay đổi, `INSERT` dòng mới hoặc `DELETE` dòng bị gỡ, giữ nguyên `LoadBatchKey` gốc của các dòng không đổi.
3. **Quản trị chất lượng dữ liệu 2 tầng (26 quy tắc động từ `meta.dq_rule_config`):**
   - **Cách ly lỗi kỹ thuật (`staging.quarantine`):** Chỉ tách 4 nhóm lỗi không thể ép kiểu vật lý (`TYPE_CAST_ERROR`, `OVERFLOW_ERROR`, `NON_FINITE_NUMBER`, `UNPARSABLE_TIMESTAMP`) kèm nguyên trạng JSONB `raw_payload`.
   - **Gắn cờ lỗi nghiệp vụ:** Toàn bộ dòng bất thường nghiệp vụ (tiền âm/hoàn tiền, cự ly `≤ 0`, giờ đón/trả nghịch đảo, mã vùng/hãng ngoài danh mục...) được giữ lại trong `FactTaxiTrip` để bảo toàn đối soát nguồn 100%, đồng thời đánh dấu qua 3 cờ (`IsTimeUsable`, `IsDistanceUsable`, `IsAmountUsable`) và ánh xạ về khóa mặc định `0` (`Unknown`).
4. **Kiến trúc Vùng đệm tạm kết hợp Kho nguồn bất biến (`Transient Staging Buffer`):**
   - Bảng `staging.raw_yellow_trips` chỉ lưu đợt nạp gần nhất (`~975 MB`/tháng thay vì `~35–40 GB` nếu tích lũy 36 tháng), trong khi 36 tệp Parquet gốc chỉ đọc (`1,61 GB`) gắn chặt `SourceFileID`, `SourceRowNumber` và `SHA-256` đảm bảo khả năng đối soát ngược và tái nạp chính xác 100% bất cứ lúc nào.
5. **Chịu lỗi cấp Chặng (`Stage-Level Checkpoint Resume`) & Cổng cứng (`Hard Gate`):**
   - Khi sự cố tắt đột ngột giữa chừng (đã kiểm chứng thực tế bằng kịch bản `docker kill` trong bộ test E2E `UP05`), phiên kế tiếp tự động nhận diện chặng gần nhất (`STAGED` / `FACT_LOADED` / `AUDITED`) và chạy tiếp thay vì nạp lại từ đầu.
   - `Hard Gate` chỉ cho phép chốt trạng thái `PUBLISHED` và nâng mốc `LSET` khi `Nguồn == Fact + Quarantine` bằng đúng 0 sai lệch và toàn bộ bài kiểm thử đạt.
6. **Không gian địa lý PostGIS & Tầng BI Mart chuẩn cộng được (`A1–A7`):**
   - `dds."DimZone"` quản lý 266 vùng (265 vùng chuẩn + `Unknown`), 263 đa giác hình học chuẩn `SRID 4326` có chỉ mục không gian `GiST`.
   - 7 bảng tổng hợp trong `mart` (`agg_trip_daily`, `agg_trip_hourly`, `agg_zone_activity`, `agg_rhythm`, `agg_trip_profile`, `agg_route_monthly`, `agg_payment_monthly`) lưu sẵn tử số và mẫu số cộng được cho mọi KPI (doanh thu, sản lượng, vận tốc trung bình, tỷ lệ tip theo thẻ, hoạt động đón–trả 2 chiều).

---

## 3. Hai Luồng Điều Phối Chính Trên Mage AI

Cả hai pipeline được cấu hình sẵn trigger chuẩn và tự động đồng bộ vào Mage ngay khi khởi động container nhờ [scripts/sync_mage_triggers.py](scripts/sync_mage_triggers.py):

| Pipeline | Mục đích & Cấu trúc | Trigger mặc định | Thời gian thực đo |
| --- | --- | --- | --- |
| **`initial_backfill_pipeline`** | **Nạp lịch sử lần đầu (Full Load) — 8 blocks:** Chuẩn bị môi trường → Quét kế hoạch tệp → Gỡ chỉ mục tạm → Nạp hàng loạt từng lô 100k dòng → Dựng lại PK/Index & xác thực 11 FK → Cổng nghiệm thu bàn giao (`81,8s`) → Dựng BI Mart (`A1–A7`) → Chốt `PUBLISHED` & xuất báo cáo | `initial_backfill_once` (chạy 1 lần cho 34 tháng đầu `2021-01..2023-10`) | **6 giờ 13 phút** (`102.154.350` dòng) |
| **`master_etl_pipeline`** | **Nạp gia tăng định kỳ (Incremental) — 9 blocks:** Kiểm tra bản đồ & dọn khóa treo → Quét `SHA-256` manifest → Nạp chunk vào staging → Cập nhật 8 bảng chiều Incremental → Lọc `quarantine` → Nạp `FactTaxiTrip` (`APPEND`/`ROW_MERGE`) → Kiểm toán chất lượng & Hard Gate (`3,0 phút`) → Cập nhật gia tăng BI Mart → Chốt `PUBLISHED` & `LSET` | `monthly_incremental_sync` (cron `0 0 5 * *` — 00:00 UTC ngày 5 hàng tháng; mặc định `inactive` chờ kích hoạt) | **42,3 phút / tháng** (`~3,37 triệu` dòng) |

---

## 4. Cấu Trúc Thư Mục Dự Án

```text
Yellow_Taxi_NYC_BI_Project/
├── compose.yaml                         # Hạ tầng Docker: PostgreSQL 16 + PostGIS 3.4 & Mage AI + dbt 1.8
├── Dockerfile                           # Đóng gói dbt-core/dbt-postgres 1.8.0, PyArrow 16.1.0, GeoPandas
├── .env.example                         # Mẫu biến môi trường kết nối (không commit mật khẩu thật)
├── postgres/
│   ├── init/                            # 7 script DDL tuần tự (01_init → 07_bigint_tripkey.sql)
│   └── verify_*.sql                     # Script kiểm chứng hạ tầng & metadata
├── lab_project/                         # Mã nguồn Mage AI Orchestration
│   ├── pipelines/                       # 2 DAG chính: initial_backfill_pipeline & master_etl_pipeline
│   ├── data_loaders/                    # Quét manifest SHA-256, kiểm tra & nạp bản đồ PostGIS
│   ├── transformers/                    # Chạy dbt Staging/Dims, Quarantine, Fact Hybrid, Audit & BI Mart
│   ├── data_exporters/                  # Đọc chunk Parquet vào staging, chốt công bố & ghi benchmark
│   └── utils/                           # Lõi bulk loader, mart builder, checkpoint recovery & step tracker
├── dbt_project/                         # Dự án biến đổi & kiểm thử dữ liệu dbt Core 1.8
│   ├── models/
│   │   ├── staging/                     # Ép kiểu an toàn, tách rejects, gắn 3 cờ DQ động (26 rules)
│   │   └── marts/                       # 8 Dims Incremental, FactTaxiTrip v1.3, 12 đối tượng BI Mart
│   ├── macros/                          # fact_hybrid_merge, mart_macros, safe_cast, dq_rules, postgis
│   ├── seeds/                           # Bảng ánh xạ Vendor/RateCode & bộ dữ liệu kiểm thử biên
│   └── tests/                           # 176 bài kiểm thử cấu trúc, toàn vẹn khóa ngoại & đối soát 3 chiều
├── scripts/                             # Tự động đồng bộ trigger, kiểm thử E2E (UP01–UP05), đối soát B03/B04
├── sql/                                 # Truy vấn nghiệp vụ B03, rà soát DQ B04 & benchmark không gian S04
├── data/mock/                           # Tập dữ liệu giả lập nhỏ phục vụ kiểm thử tự động
├── docs/                                # Hợp đồng dữ liệu, hướng dẫn vận hành, changelog & dbt_docs mới nhất
└── reports/                             # Bằng chứng đối soát B03/B04 và nghiệm thu nâng cấp UP01–UP05
```

---

## 5. Hướng Dẫn Khởi Chạy Nhanh (Quick Start)

> Chi tiết từng bước chạy đồng bộ cả nhóm xem thêm tại [docs/TEAM_QUICKSTART_RUN_PIPELINE.md](docs/TEAM_QUICKSTART_RUN_PIPELINE.md).

### Yêu cầu môi trường
- **Docker Desktop / Docker Compose** (khuyến nghị RAM ≥ 8 GB, dung lượng đĩa trống ≥ 35 GB cho toàn bộ 36 tháng).
- Thư mục dữ liệu gốc đặt tại `../../Data` (chứa 36 tệp `yellow_tripdata_YYYY-MM.parquet`, `taxi_zone_lookup.csv` và bộ Shapefile `taxi_zones.*`), được gắn chỉ đọc (`:ro`) vào `/home/src/external_data`.

### Khởi động hệ thống

```powershell
# 1. Tạo tệp biến môi trường cục bộ từ mẫu (đổi mật khẩu nếu cần)
if (-not (Test-Path .env)) { Copy-Item .env.example .env }

# 2. Kiểm tra cấu hình và dựng toàn bộ hạ tầng (PostgreSQL/PostGIS + Mage/dbt)
docker compose config --quiet
docker compose up -d --build

# 3. Kiểm tra trạng thái container và dữ liệu nguồn đã gắn thành công
docker compose ps
docker compose exec -T mage ls -lh /home/src/external_data
```

- **Giao diện điều phối Mage AI:** [http://localhost:6789](http://localhost:6789) — các trigger chuẩn (`initial_backfill_once` và `monthly_incremental_sync`) được tự động đồng bộ sau khi khởi động ~15 giây.
- **Kết nối PostgreSQL / Power BI từ máy host:** `localhost:<cổng từ docker compose port postgres 5432>`, cơ sở dữ liệu `DW_DB`.
- **Lưu ý bảo toàn dữ liệu:** Dừng container bằng `docker compose down` (giữ nguyên volume `yellow_taxi_pgdata`); chỉ dùng `docker compose down -v` khi muốn xóa trắng toàn bộ kho để dựng lại từ đầu.

---

## 6. Kiểm Thử Tự Động & Tài Liệu Kỹ Thuật

| Hạng mục | Tài liệu / Đường dẫn |
| --- | --- |
| **Hướng dẫn chạy chuẩn cho nhóm (1 trang)** | [docs/TEAM_QUICKSTART_RUN_PIPELINE.md](docs/TEAM_QUICKSTART_RUN_PIPELINE.md) |
| **Lịch sử nâng cấp BI Mart, `BIGINT` & Hybrid Incremental** | [docs/CHANGELOG_BI_MART_AND_OPTIMIZATION.md](docs/CHANGELOG_BI_MART_AND_OPTIMIZATION.md) |
| **Từ điển dữ liệu & Sơ đồ dòng chảy dbt tương tác** | [docs/dbt_docs/index.html](docs/dbt_docs/index.html) *(26 models, 176 data tests — cập nhật từ kho 36 tháng)* |
| **Hợp đồng dữ liệu (Data Contract) & Kiểm thử Mock** | [docs/DATA_CONTRACT_AND_MOCK_GUIDE.md](docs/DATA_CONTRACT_AND_MOCK_GUIDE.md) · [docs/data_contract_v1.md](docs/data_contract_v1.md) |
| **Báo cáo Staging, DQ & Đối soát tài chính 36 tháng** | [docs/B04_BAO_CAO_STAGING_DQ.md](docs/B04_BAO_CAO_STAGING_DQ.md) · [reports/b04/reconciliation_summary.md](reports/b04/reconciliation_summary.md) |
| **Truy vấn nghiệp vụ BI & Kiểm chứng độc lập Parquet** | [reports/b03/run_summary.md](reports/b03/run_summary.md) · [reports/b03/crosscheck_parquet.md](reports/b03/crosscheck_parquet.md) |
| **Kiểm thử E2E & Diễn tập chịu lỗi (`UP01–UP05`)** | [reports/up05/README.md](reports/up05/README.md) · [scripts/test_up05_e2e.py](scripts/test_up05_e2e.py) |
| **Độ phủ bảng chiều & Benchmark không gian PostGIS** | [docs/dim_coverage_report.md](docs/dim_coverage_report.md) · [sql/s04_spatial_benchmark.sql](sql/s04_spatial_benchmark.sql) |

---

## 7. Đội Ngũ Thực Hiện & Đóng Góp (Nhóm 09 — FIT HCMUS)

| Thành viên | Vai trò & Phạm vi phụ trách |
| --- | --- |
| **Phạm Lê Thanh Tú (TTU)** | **Nhóm trưởng** — Hạ tầng Docker/PostgreSQL/PostGIS (`T01`), thiết kế `FactTaxiTrip` (`T02`), điều phối `master_etl_pipeline` & `initial_backfill_pipeline` (`T03/UP03`), diễn tập chịu lỗi & kiểm thử E2E (`T04/UP05`), tối ưu `BIGINT TripKey`, chiến lược lai `fact_hybrid_merge` và tích hợp tầng `BI Mart` |
| **Nguyễn Ngọc Bình (NBINH)** | Data Contract & chuẩn hóa Staging/Quarantine (`B01`), khung chất lượng dữ liệu 26 quy tắc động (`B02/UP02`), thiết kế kiến trúc tổng hợp `BI Mart` (`A1–A7`), bộ truy vấn nghiệp vụ/audit (`B03`) và đối soát tài chính 36 tháng (`B04`) |
| **Kiều Đỗ Song Tinh (STINH)** | Thu nạp Parquet & quản trị sổ tệp `SHA-256` (`S01`), xây dựng 8 bảng chiều (`S02`), lõi nạp lịch sử khối lượng lớn (`S03`), dữ liệu không gian PostGIS & tài liệu `dbt docs` (`S04`), cơ chế phục hồi lỗi `master_recovery` (`UP04`) |
