# NYC Yellow Taxi · Pipeline ETL và kho dữ liệu (2021–2023)

![PostgreSQL](https://img.shields.io/badge/PostgreSQL_16_+_PostGIS_3.4-336791?style=flat-square&logo=postgresql&logoColor=white)
![dbt Core](https://img.shields.io/badge/dbt_Core-1.8.0-FF694B?style=flat-square&logo=dbt&logoColor=white)
![Mage AI](https://img.shields.io/badge/Mage_AI-Orchestration-6B4FBB?style=flat-square)
![PyArrow](https://img.shields.io/badge/PyArrow-16.1.0-007396?style=flat-square)
![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?style=flat-square&logo=docker&logoColor=white)
[![Power BI](https://img.shields.io/badge/Power_BI-PBIX_%2B_PBIP-F2C811?style=flat-square&logo=powerbi&logoColor=black)](dashboard/)

**[5 báo cáo kiểm thử](#kiem-thu-etl)** · [Kiến trúc pipeline](#kien-truc) · [Chạy với Mage](#chay-etl) · [Đối soát SQL](#doi-soat) · [Dashboard Power BI](#power-bi)

Nhóm 09 xây dựng hai pipeline ETL để nạp **108.870.632 dòng từ 36 tệp Parquet** vào PostgreSQL/PostGIS. Mage AI điều phối đợt nạp lịch sử và các đợt nạp gia tăng. dbt chuẩn hóa dữ liệu, kiểm tra chất lượng và tạo 7 bảng tổng hợp cho Power BI.

*Đồ án CSC12107 · Hệ thống thông tin phục vụ trí tuệ kinh doanh · FIT – HCMUS*

| Đợt nạp dữ liệu thật | Số dòng nạp thêm | Tổng dòng trong Fact | Thời gian đo được |
| --- | ---: | ---: | ---: |
| Nạp lần đầu · 01/2021–10/2023 | 102.154.350 | 102.154.350 | 6 giờ 13 phút |
| Nạp gia tăng · 11/2023 | 3.339.715 | 105.494.065 | 50,7 phút |
| Nạp gia tăng · 12/2023 | 3.376.567 | **108.870.632** | 42,3 phút |

Cả 36 tệp đều đã được công bố. [Đối soát từng tệp](reports/b04/reconciliation_by_file.csv) cho thấy số dòng và tổng của từng cột trong 9 cột tiền đều khớp giữa nguồn và Fact. Không có dòng nào bị cách ly do lỗi ép kiểu.

<a id="kiem-thu-etl"></a>

## 5 báo cáo kiểm thử pipeline

Ba báo cáo đầu kiểm tra hành vi của pipeline trên dữ liệu mẫu. Hai báo cáo cuối ghi lại quá trình nạp đủ 36 tháng dữ liệu thật. Trên GitHub, chọn tên báo cáo rồi chọn **Download raw file** để tải tệp Word.

| Báo cáo Word | Câu hỏi kiểm thử | Kết quả ghi nhận |
| --- | --- | --- |
| [01 · Nạp lần đầu trên dữ liệu mẫu](docs/verification_reports/01_Kiem_Thu_Full_Load_Du_Lieu_Mau_v13_Mart.docx) | Pipeline xử lý thế nào khi một số dòng sai kiểu dữ liệu? | 38 dòng nguồn gồm 33 dòng vào Fact và 5 dòng cách ly. Đã kiểm tra đủ 26 quy tắc chất lượng. |
| [02 · Nạp gia tăng trên dữ liệu mẫu](docs/verification_reports/02_Kiem_Thu_Incremental_Load_Du_Lieu_Mau_v13_Mart.docx) | Khi chạy lại với cùng tệp, dữ liệu có bị trùng? | Không thêm dòng, bỏ qua 7 bước và giữ nguyên mốc nạp. Cả 7 bảng tổng hợp cùng ghi nhận 81 chuyến. |
| [03 · Chịu lỗi và phục hồi](docs/verification_reports/03_Kiem_Thu_Mo_Rong_A1_A2_B1_B4_C1_C2_v13_Mart.docx) | Hệ thống có phát hiện mất dòng, thay đổi tệp nguồn và gián đoạn giữa chừng? | Khi Fact thiếu một dòng, pipeline nạp lại từ vùng đệm. Khi tệp nguồn thay đổi, pipeline bỏ mốc cũ và nạp đủ 501 dòng của phiên bản mới. |
| [04 · Nạp 34 tháng dữ liệu thật](docs/verification_reports/04_Bao_Cao_Nap_Lan_Dau_Du_Lieu_That_34_Thang_BigInt_Mart.docx) | Hai phiên bản cấu trúc Parquet có được nạp đầy đủ? | Hoàn tất 8/8 bước, công bố đủ 34 tệp. Riêng bước nghiệm thu 102.154.350 dòng mất 81,8 giây. |
| [05 · Nạp hai tháng cuối năm 2023](docs/verification_reports/05_Bao_Cao_Nap_Gia_Tang_2_Thang_Cuoi_2023_va_Hoan_Thien_36_Thang.docx) | Dữ liệu gia tăng có khớp với Fact và các bảng tổng hợp? | Hai đợt bổ sung 6.716.282 dòng. Kho đạt 108.870.632 chuyến, khớp cả 7 bảng tổng hợp A1–A7. |

<details>
<summary><strong>Nhật ký kiểm thử kỹ thuật UP01–UP05</strong></summary>

| Hạng mục | Nội dung kiểm tra |
| --- | --- |
| [UP01 · Metadata và lịch chạy](reports/up01/README.md) | Cài mới, nâng cấp metadata và khôi phục khi giao dịch gặp lỗi. |
| [UP02 · Chất lượng dữ liệu](reports/up02/README.md) | Đọc quy tắc từ cấu hình, thay đổi ngưỡng và đối chiếu số dòng cách ly. |
| [UP03 · Nạp lịch sử và giám sát](reports/up03/README.md) | Theo dõi trạng thái, thời lượng và số dòng qua từng bước nạp. |
| [UP04 · Khôi phục đợt nạp](reports/up04/README.md) | Xử lý tệp đang nạp dở và chặn công bố khi đối soát thất bại. |
| [UP05 · Kiểm thử đầu cuối](reports/up05/README.md) | Chạy 8 kịch bản trên CSDL tạm, gồm 3 lần dừng đột ngột container xử lý. Xem [mã kiểm thử](scripts/test_up05_e2e.py). |

</details>

<a id="kien-truc"></a>

## Kiến trúc pipeline ETL

```mermaid
flowchart LR
    SRC["Parquet, CSV và Shapefile"] --> STG["staging<br/>Chuẩn hóa và kiểm tra kiểu"]
    STG -->|Dòng hợp lệ về kiểu| DDS["dds<br/>FactTaxiTrip và 8 bảng chiều"]
    STG -->|Lỗi ép kiểu| Q["staging.quarantine"]
    DDS --> MART["mart<br/>7 bảng tổng hợp A1–A7"]
    MAGE["Mage AI và dbt"] -.-> STG
    MAGE -.-> DDS
    MAGE -.-> MART
    MAGE --> META["meta<br/>Tệp, quy tắc và nhật ký"]
    MART --> BI["Power BI"]
    DDS -->|5 bảng chiều| BI
    META --> BI
```

### Hai luồng nạp trên Mage AI

- **[Nạp lịch sử](lab_project/pipelines/initial_backfill_pipeline/metadata.yaml)** gồm 8 bước. Pipeline lập danh sách tệp, nạp theo lô, dựng lại chỉ mục và khóa ngoại, đối soát dữ liệu rồi tạo các bảng tổng hợp. Xem [mã nạp theo lô](lab_project/utils/backfill_core.py).
- **[Nạp gia tăng](lab_project/pipelines/master_etl_pipeline/metadata.yaml)** gồm 9 bước. Pipeline dùng SHA-256 để phát hiện thay đổi. Với tháng mới, `fact_hybrid_merge` thêm dữ liệu bằng `APPEND`. Khi tệp cũ được sửa, `ROW_MERGE` cập nhật những dòng thay đổi. Xem [mô hình FactTaxiTrip](dbt_project/models/marts/facts/FactTaxiTrip.sql).

### Kiểm soát chất lượng và phục hồi

1. **Bảo toàn dòng.** Mỗi tệp phải thỏa `số dòng nguồn = số dòng Fact + số dòng cách ly`. Lỗi ép kiểu được chuyển sang `staging.quarantine`. Chuyến có bất thường nghiệp vụ vẫn ở Fact với các cờ về thời gian, quãng đường và số tiền.
2. **Kiểm tra trước khi chạy tiếp.** Sau gián đoạn, [mã phục hồi](lab_project/utils/master_recovery.py) kiểm tra dữ liệu đã lưu tại các mốc `STAGED`, `FACT_LOADED` và `AUDITED`. Nếu dữ liệu không còn khớp, pipeline quay về mốc còn hợp lệ hoặc đọc lại tệp.
3. **Công bố sau đối soát.** Pipeline chỉ chuyển tệp sang `PUBLISHED` và cập nhật mốc thành công sau khi kiểm tra dữ liệu và hoàn tất các bảng tổng hợp. [Nhật ký từng bước](lab_project/utils/step_tracker.py) và [các view giám sát](postgres/init/03_pipeline_monitor_view.sql) cho phép truy lại từng lần chạy.

[Dự án dbt](dbt_project/) gồm 26 mô hình đã nghiệm thu với 176 kiểm thử dữ liệu và một view tra cứu chuyến bổ sung cho D2. [Quy tắc chất lượng](docs/DATA_CONTRACT_AND_MOCK_GUIDE.md) và [lịch sử tối ưu Fact, BI Mart](docs/CHANGELOG_BI_MART_AND_OPTIMIZATION.md) giải thích các quyết định thiết kế.

<a id="chay-etl"></a>

## Chạy pipeline trên máy cá nhân

### 1. Chuẩn bị môi trường

Chuẩn bị Docker Desktop, RAM từ 8 GB và ít nhất 45 GB trống trên phân vùng Docker. Đặt dữ liệu trong `../../Data` tính từ [compose.yaml](compose.yaml).

- `Yellow_Taxi_Trip/2021/`, `2022/` và `2023/` chứa 36 tệp Parquet, mỗi năm một thư mục.
- Tệp tra cứu khu vực có tên khớp `*zone*lookup*.csv`. Thư mục `taxi_zones/` chứa bộ Shapefile.

Từ thư mục gốc repo, tạo `.env` từ [mẫu cấu hình](.env.example) nếu chưa có.

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Kiểm tra thông tin đăng nhập và cổng PostgreSQL trong `.env`, sau đó khởi động các dịch vụ.

```powershell
docker compose config --quiet
docker compose up -d --build
docker compose ps
docker compose port postgres 5432
```

### 2. Nạp lần lượt ba đợt

Mở [Mage AI](http://localhost:6789) và vào **Triggers** của pipeline tương ứng. Cấu hình mặc định dành cho kho mới. Chờ đợt trước báo **Completed** rồi bắt đầu đợt tiếp theo.

| Đợt | Pipeline và trigger | Thao tác |
| --- | --- | --- |
| 1 | [initial_backfill_pipeline](lab_project/pipelines/initial_backfill_pipeline/triggers.yaml) · `initial_full_load` | Giữ `max_files = 34` và chọn **Run once**. |
| 2 | [master_etl_pipeline](lab_project/pipelines/master_etl_pipeline/triggers.yaml) · `monthly_incremental_sync` | Giữ `file_pattern = yellow_tripdata_2023-11.parquet`, chọn **Enable trigger** rồi **Run@once**. |
| 3 | `master_etl_pipeline` · `monthly_incremental_sync` | Chỉnh `file_pattern` thành `yellow_tripdata_2023-12.parquet`, lưu và chạy **Run@once**. Tạm dừng trigger nếu chỉ cần thử ba đợt. |

> Nếu cần giữ dữ liệu hiện có, bỏ qua phần xóa volume và lịch sử Mage ở mục 1 của [hướng dẫn chạy pipeline](docs/TEAM_QUICKSTART_RUN_PIPELINE.md). Khi muốn dừng dịch vụ và giữ dữ liệu, dùng `docker compose down`.

<a id="doi-soat"></a>

### 3. Đối soát sau khi nạp

Chạy truy vấn trong `DW_DB` để so sánh tổng số dòng giữa Fact và [bảng tổng hợp ngày A1](dbt_project/models/marts/bi/agg_trip_daily.sql).

```sql
SELECT
    (SELECT COUNT(*) FROM dds."FactTaxiTrip") AS fact_rows,
    SUM(trip_count) AS mart_rows,
    SUM(revenue_gross) AS gross_usd,
    SUM(revenue_net) AS net_usd
FROM mart.agg_trip_daily;
```

| Fact | A1 | Doanh thu gộp (USD) | Doanh thu thuần (USD) |
| ---: | ---: | ---: | ---: |
| 108.870.632 | 108.870.632 | 2.558.482.028,00 | 2.571.195.047,14 |

[Đối soát B04](reports/b04/reconciliation_summary.md) bao phủ 36 tệp khi so nguồn với Fact. Phép [đối chiếu qua staging](reports/b04/reconciliation_staging_3way.csv) dùng hai tệp mẫu đại diện cho hai cấu trúc nguồn.

Toàn kho có 2.509.685 chuyến gắn cờ bất thường nghiệp vụ. Doanh thu thuần chỉ cộng các chuyến có `IsAmountUsable = true`, nên có thể cao hơn tổng gộp khi loại các khoản âm.

<a id="power-bi"></a>

## Dashboard Power BI

**[Tải PBIX](dashboard/dashboard.pbix)** · [Mã nguồn PBIP](dashboard/dashboard.pbip) · [Đặc tả thiết kế](docs/BI_DASHBOARD_DESIGN_SPEC.md) · [Đối soát dashboard](docs/verification_reports/Doi_Soat_Dashboard_Chinh_Thuc.md)

Chọn **Download raw file** trên GitHub rồi mở PBIX bằng Power BI Desktop. Các trang tổng hợp dùng dữ liệu đã nhập. Trang chi tiết chuyến D2 cần kết nối PostgreSQL. Bản lưu mở tại P1. Để xem **nhật ký ETL, trạng thái và thời lượng từng bước**, chuyển đến **P5 · Giám sát ETL**. Trong chế độ chỉnh sửa, giữ **Ctrl** khi nhấp nút điều hướng.

Kho có **108.870.632 dòng**, còn dashboard phân tích **108.869.708 chuyến** theo năm đón khách 2021–2023. Kho giữ lại 924 dòng ngoài kỳ để truy vết.

<details>
<summary><strong>Hướng dẫn các trang, bộ lọc và drill-through</strong></summary>

| Trang | Câu hỏi phân tích | Thao tác gợi ý |
| --- | --- | --- |
| **P1 · Tổng quan** | Số chuyến và doanh thu thay đổi thế nào theo tháng? | Rê chuột lên cột tháng 3/2022 để xem 6 chỉ số trên tooltip T1, gồm 3.627.891 chuyến. |
| **P2 · Doanh thu & Giá** | Doanh thu thay đổi do số chuyến hay giá trị mỗi chuyến? | Chọn năm 2023, so sánh tháng 5 và tháng 6 rồi mở rộng một quận trong bảng 2.3 để xem từng khu vực. |
| **P3 · Không gian & Tuyến** | Khu vực nào đông khách và tuyến nào có doanh thu cao? | Đổi vai trò đón/trả trên bản đồ. So sánh số chuyến, tốc độ và USD/chuyến của 10 tuyến đứng đầu ở bảng 3.4. |
| **P4 · Hành vi & Biểu phí** | Tỷ trọng các hình thức thanh toán thay đổi ra sao? | Dùng biểu đồ cột chồng 100% để xem theo tháng, rồi đi sâu xuống quận. |
| **P5 · Giám sát ETL** | Đợt nạp nào mất nhiều thời gian và chậm ở bước nào? | Chọn một lượt chạy trong nhật ký để xem KPI và thời lượng từng bước. Khi bộ lọc không có kết quả, KPI hiện **Không có lượt chạy**. |

### Ba trang hỗ trợ

- **T1 · Tooltip Tháng** hiển thị số chuyến, doanh thu thuần, tăng trưởng theo tháng và cùng kỳ năm trước, doanh thu trung bình mỗi chuyến và tỷ lệ dữ liệu sạch. Rê chuột tại P1.1, P1.2, P1.3, P2.3, P4.1 hoặc D1.1 để xem theo ngữ cảnh.
- **D1 · Chi tiết Khu vực** mở từ ô khu vực sau khi mở rộng quận trên P2.3, bong bóng bản đồ P3.1 hoặc cột **Điểm đón** trên P3.4. Nhấp chuột phải, chọn **Truy xuất nguồn gốc → Chi tiết Khu vực** (*Drill through*). Trang hiển thị 8 điểm đến theo mặc định. Dùng **←** để quay lại.

- **D2 · Chi tiết chuyến** nhận tháng từ `dim_month[year_month]`. Trên P1, nhấp chuột phải vào một cột tháng ở biểu đồ 1.1 hoặc 1.3 rồi chọn **Truy xuất nguồn gốc → Chi tiết chuyến**. Nếu biểu đồ đang ở cấp năm hoặc quý, đi xuống cấp tháng trước. Cũng có thể dùng điểm dữ liệu ở cấp tháng trên P4.1, P5.3 và D1.1. Khi chọn một phần cột trên P4.1, ngữ cảnh có thể bao gồm cả phương thức thanh toán.

Mỗi dòng ứng với một `TripKey`, gồm ngày giờ đón và trả theo phút, khu vực, số khách, khoảng cách, thời lượng, tổng tiền, tiền boa, thanh toán và hãng. D2 dùng **DirectQuery** đọc [`mart.v_trip_detail`](dbt_project/models/marts/bi/v_trip_detail.sql) trên PostgreSQL `DW_DB`. View này nối `dds.FactTaxiTrip` với các bảng chiều và dùng quyền đọc của người truy vấn. Với kho đã nạp, tạo view bằng `dbt run --select v_trip_detail --profiles-dir .` trong thư mục `dbt_project` của môi trường dbt. Khi dựng mới, bước `tag:bi_mart` đã bao gồm view này. Máy xem cần kết nối được cơ sở dữ liệu và có quyền đọc Fact cùng các bảng chiều. Giới hạn thêm theo ngày để giảm thời gian truy vấn. Sau khi ETL cập nhật dữ liệu, số liệu trực tiếp có thể khác số tổng đã nhập cho đến khi làm mới mô hình.

### Bộ lọc khi chuyển trang

| Trang | Dùng chung ở thanh bên | Dùng riêng ở góc trên phải |
| --- | --- | --- |
| P1 · Tổng quan | Năm, tháng, quận, hãng | Khu vực đón, chỉ số xu hướng và chỉ số tăng trưởng tháng |
| P2 · Doanh thu | Năm, tháng, quận, ngày, hãng | Khu vực đón và thứ trong tuần |
| P3 · Không gian | Năm, tháng, quận, ngày, hãng | Vai trò đón/trả, chỉ số theo giờ và số tuyến đứng đầu |
| P4 · Hành vi | Năm, tháng | Biểu phí, nhóm khách và cự ly, áp dụng cho hồ sơ chuyến |
| P5 · Giám sát ETL | Năm, tháng chỉ tác động đến chất lượng chuyến trên 5.3 | Pipeline, trạng thái lượt chạy và phiên bản cấu trúc tệp |
| D1 · Chi tiết khu vực | Nhận điều kiện trang gốc. Năm và tháng bổ sung chỉ áp dụng tại D1 | Số điểm đến đứng đầu, hãng và ngày đón |
| D2 · Chi tiết chuyến | Nhận tháng đón và ngữ cảnh từ điểm đã chọn | Ngày đón, thanh toán và hãng |

**Xóa lọc chung** đặt lại các lựa chọn có trên thanh bên của trang đang mở và đồng bộ thay đổi sang các trang cùng dùng chúng. **↺ Lọc riêng** đặt lại các điều khiển góc phải của trang hiện tại. Trên P2 và P3, bấm **×** cạnh ngày để bỏ riêng ngày khi đổi kỳ. Khi xem D1 hoặc D2, dùng **← Quay lại** để trở về trang gốc.

**Cập nhật kho** hiển thị thời điểm công bố gần nhất của các tệp có trạng thái `PUBLISHED` trong `meta.file_manifest` tại lần nhập dữ liệu gần nhất. Các bộ lọc không làm thay đổi mốc này. Sau một đợt ETL mới, cần **Refresh** mô hình để cập nhật thẻ và các bảng tổng hợp.

Biểu đồ so sánh cùng kỳ ở P1 luôn dùng đủ 3 năm. Ở P2, MR02 so sánh trọn tháng 5 và 6 của năm gần nhất trong lựa chọn, còn MR03 so sánh trọn năm 2022 và 2023. Cả hai giữ bộ lọc địa lý và hãng. Bộ lọc thứ trong tuần không tác động đến các so sánh trọn kỳ.

</details>

<details>
<summary><strong>Kết quả phân tích và kiểm thử Power BI</strong></summary>

Tháng 6/2023, doanh thu thuần giảm **5,85%** so với tháng 5, từ **102,57** xuống **96,56 triệu USD**. Tháng 6 ít hơn một ngày, đồng thời doanh thu bình quân ngày giảm **2,72%**. Xem [số liệu MR02](reports/b03/results/MR02.csv) để kiểm tra hai yếu tố này.

| Phạm vi | Số bản ghi | Doanh thu thuần (USD) | Tỷ lệ sạch |
| --- | ---: | ---: | ---: |
| Toàn kho, gồm 36 tệp nguồn | 108.870.632 | 2.571.195.047,14 | 97,69% |
| Năm đón khách 2021–2023 | 108.869.708 | 2.571.171.264,54 | 97,70% |

- **Chênh lệch 924 bản ghi** gồm 900 dòng có năm quy ước 1900 và 24 dòng thuộc các năm khác ngoài kỳ. Xem [đối soát theo năm CB08](reports/b03/results/CB08.csv).
- **Phạm vi địa lý** cũng ảnh hưởng đến tổng. P2 tính cả 1.321.781 chuyến thuộc nhóm Unknown với 46.684.300,92 USD doanh thu thuần. Ở vai trò đón khách, KPI và bản đồ P3 chỉ tính 107.547.927 chuyến có vùng đón thuộc tập khu vực NYC.

### Kết quả kiểm thử dashboard 2.1 · 24/12/2026

[Báo cáo đối soát chính thức](docs/verification_reports/Doi_Soat_Dashboard_Chinh_Thuc.md) ghi phạm vi kiểm thử, số liệu từng tháng, các khác biệt so với thiết kế và cách tái kiểm.

| Hạng mục | Kết quả |
| --- | --- |
| [SQL và DAX](docs/verification_reports/Doi_Soat_Dashboard_Chinh_Thuc.md#dulieu) | Đã chạy 167 truy vấn DAX. **1.138/1.138** giá trị khớp kết quả PostgreSQL đã lưu theo ngưỡng đối chiếu. Kiểm tra riêng T1 cũng khớp 216/216 giá trị theo tháng. |
| [Bộ lọc và điều hướng](docs/verification_reports/Doi_Soat_Dashboard_Chinh_Thuc.md#v21) | Chọn 2022 ở P2, kiểm tra lựa chọn trên P3, P4, P5 và P1. P5 giữ nguyên KPI vận hành. Đã kiểm tra cấu hình 40 slicer và 17 bookmark. |
| [Chi tiết chuyến D2](docs/verification_reports/Doi_Soat_Dashboard_Chinh_Thuc.md#v21) | Từ P1.1 mở được tháng 03/2022 với 3.627.891 chuyến và 75.046.179,62 USD thuần. Lọc ngày 01/03 còn 113.959 chuyến. |
| [PBIX và PBIP](docs/verification_reports/Doi_Soat_Dashboard_Chinh_Thuc.md#v21) | 254/254 tệp JSON định nghĩa báo cáo khớp sau khi chuẩn hóa giá trị mặc định ở D1 và D2. |

Lần đầu tải đủ tháng trên D2 mất khoảng một phút trên máy thử. Bản đồ Map trên P3 đã hiển thị trong Power BI Desktop và còn cảnh báo vòng đời. Một số tổ hợp bộ lọc chưa được thử bằng chuột. Lần kiểm tra này chưa làm mới toàn bộ mô hình hoặc xuất bản lên Power BI Service. Xem [giới hạn](docs/verification_reports/Doi_Soat_Dashboard_Chinh_Thuc.md#v21) và [danh sách tái kiểm](docs/verification_reports/Doi_Soat_Dashboard_Chinh_Thuc.md#laplai).

</details>

<details>
<summary><strong>Mở mã nguồn và làm mới dữ liệu Power BI</strong></summary>

Mở [dashboard.pbip](dashboard/dashboard.pbip) trong Power BI Desktop. Giữ [dashboard.Report](dashboard/dashboard.Report/) và [dashboard.SemanticModel](dashboard/dashboard.SemanticModel/) cạnh tệp dự án. Các chỉ số được định nghĩa trong [`_Measures.tmdl`](dashboard/dashboard.SemanticModel/definition/tables/_Measures.tmdl).

Nếu bản clone chỉ có tệp con trỏ PBIX, cài Git LFS và chạy tại thư mục gốc repo.

```powershell
git lfs pull --include="dashboard/dashboard.pbix"
```

Mô hình kết nối `DW_DB` tại `localhost:5433`, trong khi `.env.example` dùng `POSTGRES_PORT=5432`. Sau khi ETL hoàn tất, kiểm tra cổng thực tế bằng `docker compose port postgres 5432`. Trong Power BI Desktop, vào **Data source settings** để điều chỉnh kết nối, đăng nhập rồi chọn **Refresh**. P1–P5, D1 và T1 dùng dữ liệu Import. D2 truy vấn trực tiếp theo tháng đón đã chọn.

</details>

## Mã nguồn và tài liệu

| Thành phần | Nội dung |
| --- | --- |
| [PostgreSQL](postgres/init/) · [Mage AI](lab_project/) · [dbt](dbt_project/) | [Hợp đồng dữ liệu](docs/DATA_CONTRACT_AND_MOCK_GUIDE.md), [từ điển và quan hệ giữa các mô hình](docs/dbt_docs/index.html), [lịch sử tối ưu Fact và BI Mart](docs/CHANGELOG_BI_MART_AND_OPTIMIZATION.md). |
| [Truy vấn SQL](sql/) · [Script kiểm thử](scripts/) | [Kết quả nghiệp vụ B03](reports/b03/results/), [đối soát tài chính B04](reports/b04/reconciliation_summary.md) và [phân tích chất lượng dữ liệu nguồn](docs/B04_BAO_CAO_STAGING_DQ.md). |
| [Power BI](dashboard/) | [Đặc tả v2.1](docs/BI_DASHBOARD_DESIGN_SPEC.md), [6 bản thiết kế](docs/dashboard_mockups/), [theme JSON](docs/powerbi_theme_nyc_yellow_taxi.json) và [định nghĩa các trang](dashboard/dashboard.Report/definition/pages/). |

## Nhóm 09 · FIT – HCMUS

| Thành viên | Vai trò & Phạm vi phụ trách |
| --- | --- |
| **Phạm Lê Thanh Tú (TTU)** | **Nhóm trưởng** — Hạ tầng Docker/PostgreSQL/PostGIS (`T01`), thiết kế `FactTaxiTrip` (`T02`), điều phối `master_etl_pipeline` & `initial_backfill_pipeline` (`T03/UP03`), diễn tập chịu lỗi & kiểm thử E2E (`T04/UP05`), tối ưu `BIGINT TripKey`, chiến lược `fact_hybrid_merge`, tích hợp tầng `BI Mart` và triển khai dashboard Power BI |
| **Nguyễn Ngọc Bình (NBINH)** | Data Contract & chuẩn hóa Staging/Quarantine (`B01`), khung chất lượng 26 quy tắc DQ động (`B02/UP02`), thiết kế kiến trúc tổng hợp `BI Mart` (`A1–A7`), bộ truy vấn nghiệp vụ (`B03`) và đối soát tài chính 36 tháng (`B04`) |
| **Kiều Đỗ Song Tinh (STINH)** | Thu nạp Parquet & quản trị sổ tệp `SHA-256` (`S01`), xây dựng 8 bảng chiều (`S02`), lõi nạp lịch sử khối lượng lớn (`S03`), dữ liệu không gian PostGIS & tài liệu `dbt docs` (`S04`), cơ chế phục hồi lỗi `master_recovery` (`UP04`) |
