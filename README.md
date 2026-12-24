# NYC Yellow Taxi · Kho dữ liệu và dashboard Power BI (2021–2023)

![PostgreSQL](https://img.shields.io/badge/PostgreSQL_16_+_PostGIS_3.4-336791?style=flat-square&logo=postgresql&logoColor=white)
![dbt Core](https://img.shields.io/badge/dbt_Core-1.8.0-FF694B?style=flat-square&logo=dbt&logoColor=white)
![Mage AI](https://img.shields.io/badge/Mage_AI-Orchestration-6B4FBB?style=flat-square)
![PyArrow](https://img.shields.io/badge/PyArrow-16.1.0-007396?style=flat-square)
![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?style=flat-square&logo=docker&logoColor=white)
[![Power BI](https://img.shields.io/badge/Power_BI-PBIX_%2B_PBIP-F2C811?style=flat-square&logo=powerbi&logoColor=black)](dashboard/)

**[Tải dashboard Power BI (.pbix)](dashboard/dashboard.pbix)** · [Mã nguồn Power BI](dashboard/) · [Công thức DAX](dashboard/dashboard.SemanticModel/definition/tables/_Measures.tmdl) · [Kết quả đối soát](reports/b04/reconciliation_summary.md)

Nhóm 09 xây dựng kho dữ liệu từ **36 tệp Parquet với 108.870.632 bản ghi** của NYC Yellow Taxi. Mage AI điều phối quá trình nạp, dbt xây dựng các bảng trong PostgreSQL/PostGIS và Power BI dùng dữ liệu tổng hợp để phân tích doanh thu, tuyến xe, hành vi thanh toán và tình trạng vận hành ETL.

*Đồ án CSC12107 · Hệ thống thông tin phục vụ trí tuệ kinh doanh · FIT – HCMUS*

## Khám phá dashboard

**Xem ngay trong Power BI Desktop.** Tải [`dashboard.pbix`](dashboard/dashboard.pbix) từ GitHub bằng **Download raw file**. Tệp đã chứa dữ liệu nhập sẵn, nên bạn có thể xem báo cáo trước khi khởi động Docker. Bản lưu mở ở P4. Chọn **Tổng quan** để bắt đầu từ P1. Khi dùng nút điều hướng trong chế độ chỉnh sửa, giữ **Ctrl** và nhấp chuột.

| Trang | Câu hỏi phân tích | Thao tác gợi ý |
| --- | --- | --- |
| **P1 · Tổng quan** | Số chuyến và doanh thu thay đổi thế nào theo tháng? | Rê chuột lên một cột tháng để xem 6 chỉ số trên tooltip T1. |
| **P2 · Doanh thu & Giá** | Doanh thu thay đổi do số chuyến hay giá trị mỗi chuyến? | Chọn năm 2023 và so sánh tháng 5 với tháng 6. |
| **P3 · Không gian & Tuyến** | Khu vực nào đông khách và vào giờ nào? | Chuyển giữa điểm đón và điểm trả, xem phân bố theo giờ và các tuyến đứng đầu. |
| **P4 · Hành vi & Biểu phí** | Tỷ trọng các hình thức thanh toán thay đổi ra sao? | Dùng biểu đồ cột chồng 100% để xem theo tháng, rồi đi sâu xuống quận. |
| **P5 · Giám sát ETL** | Đợt nạp nào mất nhiều thời gian và dữ liệu có lỗi gì? | Xem lịch sử nạp và thời gian từng bước. Bộ lọc vận hành độc lập với ngày chuyến xe. |

Hai trang hỗ trợ xuất hiện theo ngữ cảnh.

- **Chi tiết Khu vực (D1)** — Trên P2 hoặc P3, nhấp chuột phải vào tên khu vực (`ZoneLabel`) rồi chọn **Drill through → Chi tiết Khu vực**.
- **Tooltip Tháng (T1)** — Rê chuột lên một tháng tại 6 biểu đồ và bảng hỗ trợ T1 để xem số chuyến, doanh thu thuần, tăng trưởng so với tháng trước và cùng kỳ năm trước, doanh thu trung bình mỗi chuyến và tỷ lệ dữ liệu sạch.

**Lọc cùng ngày trên P2 và P3.** Mở **Bộ lọc nâng cao**, chọn ngày rồi đóng bảng. Dùng menu giữ bộ lọc để chuyển trang. Khi đổi sang tháng hoặc năm khác, hãy xóa ngày đã chọn để tránh lọc ra tập dữ liệu trống.

### Ví dụ phân tích và đối soát

Tháng 6/2023, doanh thu thuần giảm **5,85%** so với tháng 5, từ **102,57** xuống **96,56 triệu USD**. Tháng 6 ít hơn một ngày, đồng thời doanh thu bình quân ngày giảm **2,72%**. Có thể kiểm tra lại cả hai yếu tố trong [kết quả MR02](reports/b03/results/MR02.csv).

| Phạm vi | Số bản ghi | Doanh thu thuần |
| --- | ---: | ---: |
| Toàn bộ 36 tệp nguồn trong kho | 108.870.632 | 2.571.195.047,14 USD |
| Báo cáo lọc theo năm đón khách 2021–2023 | 108.869.708 | 2.571.171.264,54 USD |

Chênh lệch **924 bản ghi** gồm 900 dòng có năm quy ước 1900 và 24 dòng thuộc các năm khác ngoài kỳ. Kho vẫn giữ các dòng này để đối soát. Doanh thu thuần chỉ cộng các chuyến có `IsAmountUsable = true`. Xem [đối soát theo năm CB08](reports/b03/results/CB08.csv) và [đối soát từng tệp](reports/b04/reconciliation_by_file.csv).

---

## 1. Kết Quả Nghiệm Thu & Thành Quả Tối Ưu Kỹ Thuật

### 1.1. Quy mô dữ liệu thật đã nạp và đối soát 3 chiều (01/2021 – 12/2023)

Hệ thống đã vận hành hoàn chỉnh qua 2 giai đoạn thực tế: **Nạp lần đầu 34 tháng** (`102.154.350` dòng) và **Nạp gia tăng 2 tháng cuối 2023** (`6.716.282` dòng), đối soát khớp tuyệt đối **36 tệp gốc trên đĩa = Sổ `meta` = Bảng `Fact` = 7/7 bảng `BI Mart`**:

| Chỉ tiêu nghiệm thu toàn kho (36 tháng) | Giá trị đo thực tế | Đối soát |
| --- | ---: | :---: |
| Số tệp nguồn Parquet đã công bố (`PUBLISHED`) | **36 / 36 tệp** (`1,61 GB` nén gốc) | Khớp 100% |
| Tổng số chuyến xe trong `dds."FactTaxiTrip"` | **108.870.632 chuyến** (`0` dòng thất thoát) | Khớp 100% |
| Lỗi ép kiểu cách ly (`staging.quarantine`) | **0 dòng** *(4 nhóm lỗi ép kiểu vật lý)* | Khớp 100% |
| Bản ghi gắn cờ bất thường nghiệp vụ (`HasDQIssue`) | **2.509.685 chuyến** (`2,31%` — sạch `97,69%`) | Tách cờ KPI |
| Tổng doanh thu nguồn (`SUM(TotalAmount)`) | **2.558.482.028,00 USD** | Lệch `0,00 USD` |
| Tổng doanh thu hợp lệ (`IsAmountUsable = true`) | **2.571.195.047,14 USD** *(loại hoàn tiền/tiền âm)* | Lệch `0,00 USD` |
| Cấu trúc bảng chi tiết `dds."FactTaxiTrip"` | **33 cột · khóa `BIGINT` · 3 chỉ mục · 12 ràng buộc** | `0` FK mồ côi |
| Dung lượng lưu trữ `Fact` / Tầng `BI Mart` | **22 GB** (`Fact`) · **265 MB** (`7` bảng `Mart`) | Nhẹ hơn **85×** |

### 1.2. Hiệu quả tối ưu hóa kiến trúc (v1.2 → v2.0)

| Hạng mục kỹ thuật | Trước tối ưu (v1.2) | Sau tối ưu (v2.0) | Cải thiện |
| --- | --- | --- | --- |
| **Dung lượng bảng Fact (36 tháng)** | `~63 GB` (40 cột, 14 index, khóa MD5) | **`22 GB`** (33 cột, 3 index, khóa `BIGINT`) | **Giảm 65% (~3× gọn)** |
| **Chỉ mục khóa chính (`TripKey`)** | `~6,2 GB` (chèn ngẫu nhiên B-Tree) | **`2.402 MB`** (`YYYYMM × 10⁹ + row_num`) | **Giảm >60% dung lượng** |
| **Cổng nghiệm thu Full Load (34 tệp)** | `94,63 phút` (68 lượt quét rời) | **`81,8 giây`** (1 lượt `GROUP BY`) | **Nhanh hơn ~70×** |
| **Nạp gia tăng hàng tháng (~3,37M dòng)** | `~150–180 phút` (MD5 + full scan) | **`42,3 phút`** (Fact `10,5p`, Audit `3,0p`) | **Nhanh hơn 3,5–4×** |
| **Tầng đệm lưu trữ thô (`staging`)** | `~35–40 GB` nếu tích lũy 36 tháng | **Vùng đệm tạm (`975 MB`) + 36 Parquet gốc (`1,61 GB`)** | **Tiết kiệm >30 GB đĩa** |
| **Tải dữ liệu vào Power BI** | Quét trực tiếp `22 GB` / `108,87M` dòng | **Tầng `mart` cộng được chỉ `265 MB`** | **Nhẹ hơn 85×** |

---

## 2. Kiến Trúc Hệ Thống

```mermaid
flowchart LR
    SRC["Nguồn gốc (Read-Only)<br/>36 Parquet (1,61 GB)<br/>Shapefile & Lookup"]
    STG["staging<br/>Vùng đệm tạm (975 MB)<br/>Ép kiểu & 3 cờ DQ<br/>Quarantine (0 lỗi)"]
    DDS["dds (Single DDS)<br/>8 Bảng chiều + PostGIS<br/>FactTaxiTrip (33 cột)<br/>108,87M dòng · 22 GB"]
    MART["mart (BI Mart)<br/>5 Chiều + 7 Bảng A1–A7<br/>Tổng hợp cộng được<br/>265 MB (nhẹ hơn 85×)"]
    PBI["Power BI · Import<br/>5 trang phân tích và giám sát<br/>D1 · Chi tiết khu vực / T1 · Tooltip tháng"]
    META["meta — Quản trị & Điều phối Mage AI<br/>SHA-256 Manifest · Watermark · 26 DQ Rules · 10 KPIs · Checkpoint Resume · Hard Gate"]

    SRC --> STG --> DDS --> MART --> PBI
    META -.-> STG
    META -.-> DDS
    META -.-> MART
    META --> PBI
```

### Điểm nhấn kỹ thuật chính
- **Khóa chính `BIGINT` tăng dần tất định (`YYYYMM × 10⁹ + source_row_number`):** Nối tuần tự vào cuối cây B-Tree khi nạp gia tăng và tăng tốc truy vấn lọc tháng bằng PK Range Index Scan.
- **Chiến lược Nạp gia tăng Lai (`fact_hybrid_merge`):** Tự phân loại theo `SHA-256` — `APPEND` thuần cho tháng mới và `ROW_MERGE` (`UPDATE`/`INSERT`/`DELETE` đúng dòng thay đổi, giữ nguyên `LoadBatchKey` dòng cũ) khi tệp lịch sử có chỉnh sửa.
- **Kiểm soát chất lượng 2 tầng (26 quy tắc động từ `meta.dq_rule_config`):** Tách lỗi kỹ thuật ép kiểu vào `staging.quarantine` (kèm JSONB gốc), còn lỗi nghiệp vụ giữ trong `Fact` với 3 cờ sử dụng (`IsTimeUsable`, `IsDistanceUsable`, `IsAmountUsable`) và khóa `0` (`Unknown`).
- **Vùng đệm tạm kết hợp Kho nguồn bất biến:** `staging.raw_yellow_trips` chỉ giữ đợt nạp gần nhất (`~975 MB`) để phù hợp đĩa máy cá nhân, trong khi 36 tệp Parquet gốc chỉ đọc (`1,61 GB`) gắn `SHA-256` & truy vết từng dòng bảo đảm đối soát ngược 100%.
- **Chịu lỗi cấp Chặng (`Stage-Level Checkpoint Resume`) & `Hard Gate`:** Tự phục hồi từ chặng gần nhất (`STAGED` / `FACT_LOADED` / `AUDITED`) khi sự cố dừng đột ngột; chặn chốt `PUBLISHED` & `LSET` nếu sai lệch dù chỉ 1 dòng.
- **Tầng `BI Mart` (`A1–A7`) & PostGIS:** 266 vùng taxi chuẩn `SRID 4326` có chỉ mục `GiST`; 7 bảng tổng hợp thiết kế theo chuẩn cộng được (lưu sẵn tử số/mẫu số KPI) khớp từng xu với bảng `Fact`.

---

## 3. Hai Luồng Điều Phối ETL Trên Mage AI

| Pipeline | Kiến trúc & Nhiệm vụ | Lịch chạy / Trigger | Thời gian thực đo |
| --- | --- | --- | --- |
| **`initial_backfill_pipeline`** | **Full Load 8 blocks:** Chuẩn bị → Lập kế hoạch → Gỡ chỉ mục → Nạp lô 100k dòng → Dựng lại PK/Index & 11 FK → Cổng nghiệm thu (`81,8s`) → Dựng BI Mart → Chốt công bố | `initial_backfill_once` (nạp nền 34 tháng `2021-01..2023-10`) | **6 giờ 13 phút** (`102,15M` dòng) |
| **`master_etl_pipeline`** | **Incremental 9 blocks:** Kiểm tra bản đồ & dọn khóa treo → Quét `SHA-256` → Nạp chunk staging → Cập nhật 8 Dims Incremental → Quarantine → Fact `APPEND`/`ROW_MERGE` → Kiểm toán & Hard Gate (`3,0p`) → Cập nhật BI Mart → Chốt `PUBLISHED` & `LSET` | `monthly_incremental_sync` (cron `0 0 5 * *`, tự động đồng bộ khi khởi động Docker) | **42,3 phút / tháng** (`~3,37M` dòng) |

---

## 4. Kiểm Thử Tự Động & Nghiệm Thu Hệ Thống

Quy trình đảm bảo chất lượng được xây dựng theo **mô hình kiểm thử 3 tầng** xuyên suốt từ dữ liệu giả lập đến toàn bộ kho dữ liệu thật 36 tháng:

1. **Kiểm thử tự động `dbt` (176 data tests trên 26 models):** Xác thực schema, tính duy nhất khóa chính, toàn vẹn 11 khóa ngoại (`0` bản ghi mồ côi), đối soát bảo toàn số dòng `Source = Fact + Quarantine` và đối soát chéo `Fact = 7/7 BI Mart` theo từng chuyến xe và từng xu doanh thu.
2. **Diễn tập chịu lỗi & Tự phục hồi đầu-cuối ([scripts/test_up05_e2e.py](scripts/test_up05_e2e.py)):** Kiểm chứng tự động các kịch bản vận hành thực tế gồm nạp đa tệp, chạy lại lũy đẳng (`idempotent`), tiêm lỗi ép kiểu `quarantine`, kích hoạt `docker kill` thật giữa các chặng để kiểm tra Checkpoint Resume, chặn `Hard Gate` khi kiểm thử lỗi và cập nhật từng dòng bằng `ROW_MERGE` (chi tiết tại [reports/up05/README.md](reports/up05/README.md)).
3. **Bộ 5 Báo cáo Nghiệm thu Độc lập (từ dữ liệu mẫu đến 108,87 triệu dòng thật):**

| STT | Kịch bản & Phạm vi nghiệm thu | Kết quả kiểm chứng chính | Báo cáo |
| :---: | --- | --- | :---: |
| **01** | **Full Load dữ liệu mẫu** *(v1.3 + BI Mart)* | Đạt 100% bảo toàn dòng, 8 bảng chiều, 33 cột, 3 chỉ mục, 12 ràng buộc và đối soát `A1–A7` | [Báo cáo 01 (.docx)](docs/verification_reports/01_Kiem_Thu_Full_Load_Du_Lieu_Mau_v13_Mart.docx) |
| **02** | **Incremental Load dữ liệu mẫu** *(đa đợt + Mart)* | Đạt 100% cập nhật nối tiếp, không trùng lặp, giữ nguyên dữ liệu cũ và khớp 7/7 bảng Mart | [Báo cáo 02 (.docx)](docs/verification_reports/02_Kiem_Thu_Incremental_Load_Du_Lieu_Mau_v13_Mart.docx) |
| **03** | **Kiểm thử mở rộng A1–A2, B1–B4, C1–C2** *(chịu lỗi)* | Đạt 8/8 kịch bản: tách lỗi ép kiểu `quarantine`, gắn cờ DQ, `Hard Gate` chặn công bố, phục hồi sau `docker kill` | [Báo cáo 03 (.docx)](docs/verification_reports/03_Kiem_Thu_Mo_Rong_A1_A2_B1_B4_C1_C2_v13_Mart.docx) |
| **04** | **Full Load dữ liệu thật 34 tháng** *(2021-01..2023-10)* | Đạt 100% **`102.154.350` dòng**, hợp nhất 2 schema nguồn, Handover Gate `81,8s`, gọn `21 GB` | [Báo cáo 04 (.docx)](docs/verification_reports/04_Bao_Cao_Nap_Lan_Dau_Du_Lieu_That_34_Thang_BigInt_Mart.docx) |
| **05** | **Incremental 2 tháng cuối & Hoàn thiện 36 tháng** | Đạt 100% **`108.870.632` dòng** (`2,571 tỷ USD`), `42,3p/tháng`, giải trình tầng đệm tạm, BI Mart `265 MB` | [Báo cáo 05 (.docx)](docs/verification_reports/05_Bao_Cao_Nap_Gia_Tang_2_Thang_Cuoi_2023_va_Hoan_Thien_36_Thang.docx) |

---

## 5. Cấu Trúc Thư Mục & Khởi Chạy Nhanh

```text
Yellow_Taxi_NYC_BI_Project/
├── dashboard/                       # PBIX, PBIP, dashboard.Report (PBIR) và dashboard.SemanticModel (TMDL)
├── compose.yaml / Dockerfile        # Hạ tầng Docker: PostgreSQL 16 + PostGIS 3.4 & Mage AI + dbt 1.8
├── postgres/init/                   # 7 script DDL tuần tự (01_init → 07_bigint_tripkey.sql)
├── lab_project/                     # 2 Mage DAGs (8 & 9 blocks), loaders, transformers, utils
├── dbt_project/                     # 26 models (staging, 8 dims, Fact v1.3, 12 BI Mart), macros, 176 tests
├── scripts/                         # Tự động đồng bộ trigger, kiểm thử E2E UP05, đối soát B03/B04
├── sql/                             # Truy vấn phân tích B03, kiểm tra DQ B04 & benchmark PostGIS S04
├── docs/                            # Data Contract, Changelog tối ưu, dbt_docs & 5 báo cáo nghiệm thu
└── reports/                         # Kết quả đối soát tài chính B03/B04 & bằng chứng E2E UP01–UP05
```

### Mở mã nguồn và làm mới Power BI

- **Chỉnh sửa báo cáo** bằng cách mở [`dashboard.pbip`](dashboard/dashboard.pbip) trong Power BI Desktop. Giữ nguyên hai thư mục [`dashboard.Report`](dashboard/dashboard.Report/) và [`dashboard.SemanticModel`](dashboard/dashboard.SemanticModel/) cạnh tệp dự án.
- **Lấy bản PBIX qua Git** bằng lệnh `git lfs pull --include="dashboard/dashboard.pbix"` tại thư mục gốc repo nếu bản clone chỉ chứa tệp con trỏ Git LFS.
- **Làm mới dữ liệu** sau khi ETL đã nạp các bảng `mart` và `meta`. Mô hình dùng PostgreSQL tại `localhost:5433`, cơ sở dữ liệu `DW_DB`. Kiểm tra cổng bằng `docker compose port postgres 5432`, điều chỉnh trong **Data source settings** nếu cần, đăng nhập và chọn **Refresh**. Báo cáo dùng chế độ Import nên dữ liệu P5 cũng phản ánh lần làm mới gần nhất.

### Khởi chạy hệ thống bằng Docker Compose

Yêu cầu **Docker Desktop**, RAM ≥ 8 GB, dung lượng đĩa trống ≥ 35 GB và thư mục dữ liệu nguồn đặt tại `../../Data` (chứa 36 tệp Parquet, `taxi_zone_lookup.csv` và bộ Shapefile `taxi_zones.*`).

```powershell
# 1. Tạo tệp biến môi trường từ mẫu
if (-not (Test-Path .env)) { Copy-Item .env.example .env }

# 2. Kiểm tra cấu hình và khởi chạy PostgreSQL/PostGIS + Mage/dbt
docker compose config --quiet
docker compose up -d --build
docker compose ps
```

- **Mage AI UI:** [http://localhost:6789](http://localhost:6789) *(trigger chuẩn tự đồng bộ sau ~15 giây)*.
- **PostgreSQL / Power BI:** kết nối tới `localhost:<cổng từ docker compose port postgres 5432>`, cơ sở dữ liệu `DW_DB`.
- Dừng an toàn không mất dữ liệu bằng `docker compose down` *(giữ volume `yellow_taxi_pgdata`)*.

---

## 6. Tài Liệu Kỹ Thuật Cốt Lõi

| Tài liệu | Nội dung chính |
| --- | --- |
| [Thiết kế Dashboard Power BI v2.0](docs/BI_DASHBOARD_DESIGN_SPEC.md) | Đặc tả ban đầu, [6 bản thiết kế](docs/dashboard_mockups/) và [Theme JSON](docs/powerbi_theme_nyc_yellow_taxi.json). Bản triển khai gồm 5 trang chính, D1 và T1 trong [mã nguồn báo cáo](dashboard/dashboard.Report/definition/pages/). |
| [Từ điển dữ liệu & Lineage `dbt docs`](docs/dbt_docs/index.html) | Mô tả chi tiết 26 models, 176 tests và đồ thị phụ thuộc (cập nhật từ kho 36 tháng) |
| [Hợp đồng dữ liệu (`Data Contract v1.2`)](docs/DATA_CONTRACT_AND_MOCK_GUIDE.md) | Quy ước schema 2 phiên bản nguồn, chuẩn hóa, quy tắc DQ và tập kiểm thử biên |
| [Lịch sử tối ưu hóa & Kiến trúc BI Mart](docs/CHANGELOG_BI_MART_AND_OPTIMIZATION.md) | Phân tích kỹ thuật chuyển `TripKey BIGINT`, `fact_hybrid_merge` và tầng tổng hợp `A1–A7` |
| [Báo cáo Staging, DQ & Đối soát 36 tháng](docs/B04_BAO_CAO_STAGING_DQ.md) | Đối soát tài chính 9 cột tiền, phân tích ca cực trị và kiểm chứng độc lập từ Parquet |

---

## 7. Đội Ngũ Thực Hiện (Nhóm 09 — FIT HCMUS)

| Thành viên | Vai trò & Phạm vi phụ trách |
| --- | --- |
| **Phạm Lê Thanh Tú (TTU)** | **Nhóm trưởng** — Hạ tầng Docker/PostgreSQL/PostGIS (`T01`), thiết kế `FactTaxiTrip` (`T02`), điều phối `master_etl_pipeline` & `initial_backfill_pipeline` (`T03/UP03`), diễn tập chịu lỗi & kiểm thử E2E (`T04/UP05`), tối ưu `BIGINT TripKey`, chiến lược `fact_hybrid_merge`, tích hợp tầng `BI Mart` và triển khai dashboard Power BI |
| **Nguyễn Ngọc Bình (NBINH)** | Data Contract & chuẩn hóa Staging/Quarantine (`B01`), khung chất lượng 26 quy tắc DQ động (`B02/UP02`), thiết kế kiến trúc tổng hợp `BI Mart` (`A1–A7`), bộ truy vấn nghiệp vụ (`B03`) và đối soát tài chính 36 tháng (`B04`) |
| **Kiều Đỗ Song Tinh (STINH)** | Thu nạp Parquet & quản trị sổ tệp `SHA-256` (`S01`), xây dựng 8 bảng chiều (`S02`), lõi nạp lịch sử khối lượng lớn (`S03`), dữ liệu không gian PostGIS & tài liệu `dbt docs` (`S04`), cơ chế phục hồi lỗi `master_recovery` (`UP04`) |
