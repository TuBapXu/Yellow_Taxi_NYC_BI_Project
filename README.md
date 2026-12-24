# NYC Yellow Taxi · Kho dữ liệu và dashboard Power BI (2021–2023)

![PostgreSQL](https://img.shields.io/badge/PostgreSQL_16_+_PostGIS_3.4-336791?style=flat-square&logo=postgresql&logoColor=white)
![dbt Core](https://img.shields.io/badge/dbt_Core-1.8.0-FF694B?style=flat-square&logo=dbt&logoColor=white)
![Mage AI](https://img.shields.io/badge/Mage_AI-Orchestration-6B4FBB?style=flat-square)
![PyArrow](https://img.shields.io/badge/PyArrow-16.1.0-007396?style=flat-square)
![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?style=flat-square&logo=docker&logoColor=white)
[![Power BI](https://img.shields.io/badge/Power_BI-PBIX_%2B_PBIP-F2C811?style=flat-square&logo=powerbi&logoColor=black)](dashboard/)

**[Tải dashboard (.pbix)](dashboard/dashboard.pbix)** · [Mã nguồn Power BI](dashboard/) · **[Báo cáo đối soát chính thức](docs/verification_reports/Doi_Soat_Dashboard_Chinh_Thuc.md)** · [Đặc tả thiết kế](docs/BI_DASHBOARD_DESIGN_SPEC.md)

Nhóm 09 xây dựng kho dữ liệu từ **36 tệp Parquet với 108.870.632 bản ghi** của NYC Yellow Taxi. Dashboard Power BI giúp phân tích doanh thu, tuyến xe, hành vi thanh toán và theo dõi quá trình nạp dữ liệu từ tháng 1/2021 đến tháng 12/2023.

*Đồ án CSC12107 · Hệ thống thông tin phục vụ trí tuệ kinh doanh · FIT – HCMUS*

## Mở và khám phá dashboard

Trên GitHub, mở [dashboard.pbix](dashboard/dashboard.pbix), chọn **Download raw file** rồi mở bằng Power BI Desktop. Tệp đã chứa dữ liệu, nên bạn có thể xem ngay khi chưa chạy Docker. Bản lưu mở tại **P1 · Tổng quan**. Trong chế độ chỉnh sửa, giữ **Ctrl** khi nhấp vào các nút điều hướng.

| Trang | Câu hỏi phân tích | Thao tác gợi ý |
| --- | --- | --- |
| **P1 · Tổng quan** | Số chuyến và doanh thu thay đổi thế nào theo tháng? | Rê chuột lên cột tháng 3/2022 để xem 6 chỉ số trên tooltip T1, gồm 3.627.891 chuyến. |
| **P2 · Doanh thu & Giá** | Doanh thu thay đổi do số chuyến hay giá trị mỗi chuyến? | Chọn năm 2023, so sánh tháng 5 và tháng 6 rồi mở rộng một quận trong bảng 2.3 để xem từng khu vực. |
| **P3 · Không gian & Tuyến** | Khu vực nào đông khách và tuyến nào có doanh thu cao? | Đổi vai trò đón/trả trên bản đồ. So sánh số chuyến, tốc độ và USD/chuyến của 10 tuyến đứng đầu ở bảng 3.4. |
| **P4 · Hành vi & Biểu phí** | Tỷ trọng các hình thức thanh toán thay đổi ra sao? | Dùng biểu đồ cột chồng 100% để xem theo tháng, rồi đi sâu xuống quận. |
| **P5 · Giám sát ETL** | Đợt nạp nào mất nhiều thời gian và chậm ở bước nào? | Chọn một lượt chạy trong nhật ký để xem KPI và thời lượng từng bước. Khi bộ lọc không có kết quả, KPI hiện **Không có lượt chạy**. |

### Hai trang hỗ trợ

- **T1 · Tooltip Tháng** hiển thị số chuyến, doanh thu thuần, tăng trưởng theo tháng và cùng kỳ năm trước, doanh thu trung bình mỗi chuyến và tỷ lệ dữ liệu sạch. Rê chuột tại P1.1, P1.2, P1.3, P2.3, P4.1 hoặc D1.1 để xem theo ngữ cảnh.
- **D1 · Chi tiết Khu vực** mở từ ô khu vực sau khi mở rộng quận trên P2.3, bong bóng bản đồ P3.1 hoặc cột **Điểm đón** trên P3.4. Nhấp chuột phải, chọn **Truy xuất nguồn gốc → Chi tiết Khu vực** (*Drill through*). Trang hiển thị 8 điểm đến theo mặc định. Dùng **←** để quay lại.

### Bộ lọc khi chuyển trang

| Bộ lọc | Phạm vi tác động |
| --- | --- |
| Năm và tháng | P1–P4. Chọn tháng 5 và hai năm để so sánh cùng tháng giữa hai năm. |
| Quận | P1–P3. P4 dùng năm, tháng và biểu phí cho hồ sơ chuyến. |
| Ngày cụ thể và hãng | P2 và P3 dùng chung trong **Bộ lọc nâng cao**. Thanh bên hiển thị lựa chọn ngay cả khi đóng bảng lọc. |
| Vai trò đón/trả và Top N | Vai trò đón/trả điều khiển bản đồ và bảng nhiệt P3. Số tuyến trên P3 và số điểm đến trên D1 được chọn riêng. |
| Biểu phí | Chỉ lọc hồ sơ chuyến trên P4. Cơ cấu thanh toán và KPI thẻ vẫn tính mọi biểu phí. |
| Pipeline, trạng thái và schema | Chỉ dùng trong P5. Pipeline và trạng thái lọc lượt chạy, schema lọc tệp. Biểu đồ chất lượng chuyến ở P5 giữ toàn kỳ. |

Menu trên giữ các lựa chọn đang áp dụng. Nút **↺** đặt lại các bộ lọc của trang hiện tại, kể cả bộ lọc dùng chung. Menu dưới đặt lại bộ lọc trên trang đích. Đặt lại P5 không ảnh hưởng đến P1–P4. Lọc thêm ở D1 không thay đổi trang gốc.

Khi ngày đã chọn nằm ngoài kỳ mới, nhấn **×** cạnh cảnh báo đỏ để bỏ riêng ngày. Màu hổ phách cho biết chỉ một phần số ngày đã chọn thuộc kỳ hiện tại. **Xóa cả kỳ** bỏ năm, tháng và ngày, đồng thời giữ quận và hãng.

Biểu đồ so sánh cùng kỳ ở P1 luôn dùng đủ 3 năm. Ở P2, MR02 so sánh trọn tháng 5 và 6 của năm gần nhất trong lựa chọn, còn MR03 so sánh trọn năm 2022 và 2023. Cả hai vẫn áp dụng quận và hãng đã chọn.

## Kết quả phân tích và đối soát

Tháng 6/2023, doanh thu thuần giảm **5,85%** so với tháng 5, từ **102,57** xuống **96,56 triệu USD**. Tháng 6 ít hơn một ngày, đồng thời doanh thu bình quân ngày giảm **2,72%**. Xem [số liệu MR02](reports/b03/results/MR02.csv) để kiểm tra hai yếu tố này.

| Phạm vi | Số bản ghi | Doanh thu thuần (USD) | Tỷ lệ sạch |
| --- | ---: | ---: | ---: |
| Toàn kho, gồm 36 tệp nguồn | 108.870.632 | 2.571.195.047,14 | 97,69% |
| Năm đón khách 2021–2023 | 108.869.708 | 2.571.171.264,54 | 97,70% |

- **Chênh lệch 924 bản ghi** gồm 900 dòng có năm quy ước 1900 và 24 dòng thuộc các năm khác ngoài kỳ. Kho giữ các dòng này để truy vết. Doanh thu thuần chỉ cộng các chuyến có `IsAmountUsable = true`.
- **Phạm vi địa lý** cũng ảnh hưởng đến tổng. P2 tính cả 1.321.781 chuyến thuộc nhóm Unknown với 46.684.300,92 USD doanh thu thuần. Ở vai trò đón khách, KPI và bản đồ P3 chỉ tính 107.547.927 chuyến có vùng đón thuộc tập khu vực NYC.
- **Chất lượng dữ liệu** toàn kho có 2.509.685 chuyến gắn cờ nghiệp vụ. Không có dòng nào bị cách ly do lỗi ép kiểu. Xem [CB08 theo năm](reports/b03/results/CB08.csv) và [đối soát từng tệp](reports/b04/reconciliation_by_file.csv).

### Kết quả kiểm thử ngày 24/12/2026

[Báo cáo đối soát chính thức](docs/verification_reports/Doi_Soat_Dashboard_Chinh_Thuc.md) ghi phạm vi kiểm thử, số liệu từng tháng, các khác biệt so với thiết kế và cách tái kiểm.

| Hạng mục | Kết quả |
| --- | --- |
| [SQL và DAX](docs/verification_reports/Doi_Soat_Dashboard_Chinh_Thuc.md#dulieu) | Đã chạy 167 truy vấn DAX. **1.138/1.138** giá trị khớp kết quả PostgreSQL đã lưu theo ngưỡng đối chiếu. Kiểm tra riêng T1 cũng khớp 216/216 giá trị theo tháng. |
| [Bộ lọc và điều hướng](docs/verification_reports/Doi_Soat_Dashboard_Chinh_Thuc.md#loc) | Đã rà 5 nhóm bộ lọc đồng bộ và mở được D1 từ cả 3 nguồn trên P2 và P3. |
| [PBIX và PBIP](docs/verification_reports/Doi_Soat_Dashboard_Chinh_Thuc.md#nguon) | 348/348 tệp JSON định nghĩa báo cáo khớp sau khi chuẩn hóa một giá trị mặc định ở D1. |

Bản đồ Map trên P3 đã hiển thị trong Power BI Desktop và còn cảnh báo vòng đời. Một số tổ hợp bộ lọc chưa được thử bằng chuột. Lần kiểm tra này chưa làm mới toàn bộ mô hình hoặc xuất bản lên Power BI Service. Xem [giới hạn](docs/verification_reports/Doi_Soat_Dashboard_Chinh_Thuc.md#ton) và [danh sách tái kiểm](docs/verification_reports/Doi_Soat_Dashboard_Chinh_Thuc.md#laplai).

## Kiến trúc dữ liệu

```mermaid
flowchart LR
    SRC["36 tệp Parquet<br/>Shapefile và bảng tra"] --> STG["staging<br/>Chuẩn hóa và cách ly lỗi"]
    STG --> DDS["dds<br/>FactTaxiTrip, 8 bảng chiều và PostGIS"]
    DDS --> MART["mart<br/>7 bảng tổng hợp A1–A7"]
    MART --> PBI["Power BI Import<br/>P1–P5, D1 và T1"]
    DDS -->|5 bảng chiều| PBI
    META["meta<br/>Tệp, quy tắc DQ và nhật ký ETL"] --> PBI
    MAGE["Mage AI và dbt"] -.-> STG
    MAGE -.-> DDS
    MAGE -.-> MART
    MAGE -.-> META
```

Mage AI điều phối hai pipeline trên PostgreSQL 16 và PostGIS. dbt quản lý 26 mô hình và 176 kiểm thử dữ liệu.

| Pipeline | Dữ liệu đã nạp | Cách hoạt động |
| --- | --- | --- |
| [initial_backfill_pipeline](lab_project/pipelines/initial_backfill_pipeline/metadata.yaml) | 34 tháng từ 01/2021 đến 10/2023, **102.154.350 dòng** | Nạp theo lô, dựng lại chỉ mục và khóa ngoại, kiểm tra dữ liệu rồi tạo các bảng tổng hợp. |
| [master_etl_pipeline](lab_project/pipelines/master_etl_pipeline/metadata.yaml) | 11–12/2023, **6.716.282 dòng** | Phát hiện tệp mới hoặc thay đổi bằng SHA-256. Hai lần nạp tăng mất lần lượt 50,7 và 42,3 phút. |

- **Nạp gia tăng.** Khóa `TripKey` dùng `BIGINT` với công thức `YYYYMM × 10⁹ + source_row_number`. `fact_hybrid_merge` thêm tháng mới bằng `APPEND` và cập nhật các dòng thay đổi trong tệp cũ bằng `ROW_MERGE`.
- **Kiểm soát chất lượng.** Lỗi ép kiểu được đưa vào `staging.quarantine`. Các chuyến có vấn đề nghiệp vụ vẫn ở bảng Fact với cờ thời gian, quãng đường và số tiền theo 26 quy tắc trong `meta.dq_rule_config`.
- **Khôi phục khi gián đoạn.** Pipeline lưu tiến độ ở từng chặng và kiểm tra dữ liệu trước khi chuyển tệp sang `PUBLISHED`. Xem [kịch bản kiểm thử đầu cuối](scripts/test_up05_e2e.py) và [kết quả UP05](reports/up05/README.md).

## Chạy dự án tại máy cá nhân

### Mở mã nguồn Power BI

Mở [dashboard.pbip](dashboard/dashboard.pbip) trong Power BI Desktop. Giữ [dashboard.Report](dashboard/dashboard.Report/) và [dashboard.SemanticModel](dashboard/dashboard.SemanticModel/) cạnh tệp dự án. Các chỉ số được định nghĩa trong [`_Measures.tmdl`](dashboard/dashboard.SemanticModel/definition/tables/_Measures.tmdl).

Nếu bản clone chỉ có tệp con trỏ PBIX, cài Git LFS và chạy tại thư mục gốc repo.

```powershell
git lfs pull --include="dashboard/dashboard.pbix"
```

### Khởi động kho dữ liệu và làm mới báo cáo

Chuẩn bị Docker Desktop, RAM từ 8 GB và ít nhất 45 GB trống trên phân vùng Docker. Đặt dữ liệu trong `../../Data` tính từ [compose.yaml](compose.yaml).

- `Yellow_Taxi_Trip/2021/`, `2022/` và `2023/` chứa 36 tệp Parquet, mỗi năm một thư mục.
- Tệp tra cứu khu vực có tên khớp `*zone*lookup*.csv`. Thư mục `taxi_zones/` chứa bộ Shapefile.

1. Tạo `.env` từ [mẫu cấu hình](.env.example) nếu chưa có.

   ```powershell
   if (-not (Test-Path .env)) { Copy-Item .env.example .env }
   ```

2. Kiểm tra thông tin đăng nhập. Mô hình Power BI đang dùng `localhost:5433` và cơ sở dữ liệu `DW_DB`. Tệp mẫu dùng `POSTGRES_PORT=5432`. Có thể đặt `POSTGRES_PORT=5433` trong `.env` trước khi khởi động nếu cổng này còn trống, hoặc dùng cổng thực tế ở bước 4.

   ```powershell
   docker compose config --quiet
   docker compose up -d --build
   docker compose ps
   docker compose port postgres 5432
   ```

3. Mở [Mage AI](http://localhost:6789) và làm theo [hướng dẫn chạy pipeline](docs/TEAM_QUICKSTART_RUN_PIPELINE.md) để nạp dữ liệu và kiểm tra các bảng `dds`, `mart`, `meta`.
4. Trong Power BI Desktop, vào **Data source settings**, đối chiếu cổng với kết quả `docker compose port postgres 5432`, đăng nhập rồi chọn **Refresh**. Mô hình dùng Import, nên P5 phản ánh lần làm mới gần nhất.

Dùng `docker compose down` để dừng dịch vụ và giữ volume dữ liệu.

## Mã nguồn và tài liệu

| Thành phần | Nội dung |
| --- | --- |
| [Power BI](dashboard/) | [Đặc tả v2.0](docs/BI_DASHBOARD_DESIGN_SPEC.md), [6 bản thiết kế](docs/dashboard_mockups/), [theme JSON](docs/powerbi_theme_nyc_yellow_taxi.json) và [định nghĩa các trang](dashboard/dashboard.Report/definition/pages/). |
| [PostgreSQL](postgres/init/) · [Mage AI](lab_project/) · [dbt](dbt_project/) | [Hợp đồng dữ liệu](docs/DATA_CONTRACT_AND_MOCK_GUIDE.md), [từ điển và quan hệ giữa các mô hình](docs/dbt_docs/index.html), [lịch sử tối ưu Fact và BI Mart](docs/CHANGELOG_BI_MART_AND_OPTIMIZATION.md). |
| [Truy vấn SQL](sql/) · [Script kiểm thử](scripts/) | [Kết quả nghiệp vụ B03](reports/b03/results/), [đối soát tài chính B04](reports/b04/reconciliation_summary.md) và [phân tích chất lượng dữ liệu nguồn](docs/B04_BAO_CAO_STAGING_DQ.md). |

## Nhóm thực hiện · Nhóm 09, FIT – HCMUS

| Thành viên | Vai trò & Phạm vi phụ trách |
| --- | --- |
| **Phạm Lê Thanh Tú (TTU)** | **Nhóm trưởng** — Hạ tầng Docker/PostgreSQL/PostGIS (`T01`), thiết kế `FactTaxiTrip` (`T02`), điều phối `master_etl_pipeline` & `initial_backfill_pipeline` (`T03/UP03`), diễn tập chịu lỗi & kiểm thử E2E (`T04/UP05`), tối ưu `BIGINT TripKey`, chiến lược `fact_hybrid_merge`, tích hợp tầng `BI Mart` và triển khai dashboard Power BI |
| **Nguyễn Ngọc Bình (NBINH)** | Data Contract & chuẩn hóa Staging/Quarantine (`B01`), khung chất lượng 26 quy tắc DQ động (`B02/UP02`), thiết kế kiến trúc tổng hợp `BI Mart` (`A1–A7`), bộ truy vấn nghiệp vụ (`B03`) và đối soát tài chính 36 tháng (`B04`) |
| **Kiều Đỗ Song Tinh (STINH)** | Thu nạp Parquet & quản trị sổ tệp `SHA-256` (`S01`), xây dựng 8 bảng chiều (`S02`), lõi nạp lịch sử khối lượng lớn (`S03`), dữ liệu không gian PostGIS & tài liệu `dbt docs` (`S04`), cơ chế phục hồi lỗi `master_recovery` (`UP04`) |
