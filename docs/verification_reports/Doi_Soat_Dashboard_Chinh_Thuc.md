# Báo cáo đối soát chính thức · NYC Yellow Taxi

**Ngày kiểm tra 24/12/2026** · Kỳ phân tích **01/2021–12/2023** · PostgreSQL `DW_DB` · Power BI Desktop

<a id="v21"></a>

## Phiên bản 2.1 · Bộ lọc và chi tiết chuyến

**Đã kiểm tra trên Power BI Desktop ngày 24/12/2026.** [PBIX](../../dashboard/dashboard.pbix) và [PBIP](../../dashboard/dashboard.pbip) mở mặc định tại P1. Năm, tháng, quận và hãng đều để **Tất cả**. Kỳ đón 2021–2023 gồm **108.869.708 chuyến**. Xem [phạm vi bộ lọc từng trang](../../README.md#bộ-lọc-khi-chuyển-trang) và [đặc tả](../BI_DASHBOARD_DESIGN_SPEC.md).

### Bộ lọc và thời điểm cập nhật

| Kiểm tra | Kết quả |
| --- | --- |
| Giao diện Desktop | Chọn năm 2022 trên P2 rồi chuyển qua P3, P4, P5 và P1. Cả bốn trang đều nhận năm đã chọn. P1 và P2 cùng hiện 862,62 triệu USD doanh thu thuần. Bỏ chọn 2022 ở P1 trả về 108,87 triệu chuyến. |
| Phạm vi thời gian | Năm và tháng dùng chung P1–P5. P5.3 chỉ hiện 12 tháng của 2022 trong phép thử. KPI vận hành vẫn hiện 3/3 lượt chạy thành công và 36/36 tệp đồng bộ. |
| Bộ lọc theo nghiệp vụ | Quận và hãng đồng bộ P1–P3. Ngày đón chỉ đồng bộ P2–P3. Các slicer ở góc phải thuộc trang đang mở. D1 và D2 giữ ngữ cảnh truyền vào từ điểm dữ liệu. |
| Mốc cập nhật kho | Thẻ trên 7 trang ngoài T1 hiện **23/12/2026 01:21** (UTC+7) ở lần nhập đã kiểm tra. Measure dùng giá trị lớn nhất của `meta.file_manifest.last_updated_at` với trạng thái `PUBLISHED`, bỏ qua các bộ lọc. Thử lọc theo một tháng và một phiên bản nguồn không tồn tại vẫn cho cùng mốc. Sau khi ETL công bố dữ liệu mới, cần làm mới mô hình Import. |
| Kiểm tra định nghĩa | 8 trang, 225 visual, 40 slicer, 5 nhóm đồng bộ và 17 bookmark. Các nút có đích hợp lệ. Đã kiểm tra riêng phạm vi của **Xóa lọc chung**, **↺ Lọc riêng**, các tương tác và vị trí điều khiển ở thanh bên cùng hàng trên. |

### Từ tháng đến từng chuyến

Trên **P1.1**, nhấp chuột phải vào cột **2022-03** rồi chọn **Truy xuất nguồn gốc → Chi tiết chuyến**. [D2](../../dashboard/dashboard.Report/definition/pages/d2b00000000000000008/page.json) có 3 KPI và bảng 15 cột. Chọn **01/03/2022** ở góc phải để thu hẹp tập kết quả, rồi bỏ ngày để trở lại cả tháng. Bảng lấy trực tiếp dữ liệu từ [view PostgreSQL](../../dbt_project/models/marts/bi/v_trip_detail.sql) qua [TripDetail](../../dashboard/dashboard.SemanticModel/definition/tables/TripDetail.tmdl).

| Điều kiện kiểm tra | Số chuyến | Doanh thu thuần (USD) | Kiểm chứng |
| --- | ---: | ---: | --- |
| 03/2022 | 3.627.891 | 75.046.179,62 | Desktop, DAX Import, DirectQuery và PostgreSQL khớp. Tổng tiền gốc 74.711.893,56 USD. |
| 01/03/2022 | 113.959 | 2.299.650,10 | Đã chọn ngày và bỏ chọn trên Desktop. Số chuyến trở về 3.627.891 khi bỏ ngày. |
| Quận đón Manhattan, 03/2022 | 3.259.742 | 57.334.762,49 | Truy vấn DAX trên mô hình kết hợp, kiểm tra quan hệ từ quận đón đến chuyến. |
| Không xác định duy nhất một tháng | — | — | Measure số chuyến và doanh thu thuần của D2 trả về trống. |

Đối chiếu chuyến `202203000000001` ngày 01/03/2022 cho kết quả Flatiron 00:13 → Seaport 00:24, 2,4 dặm, 687 giây, hãng CMT, thanh toán tiền mặt, tổng tiền 13,80 USD. Thời điểm đón và trả hiển thị đến phút. Thời lượng lấy theo giây từ Fact.

<details>
<summary>Truy vấn để kiểm tra lại tháng 03/2022</summary>

Chạy trên PostgreSQL với quyền đọc kho. Đổi hai cận thành `20220301` và `20220302` để kiểm tra riêng ngày đầu tháng.

```sql
SELECT COUNT(*) AS trips,
       SUM("TotalAmount") AS gross_usd,
       SUM("TotalAmount") FILTER (WHERE "IsAmountUsable") AS net_usd
FROM dds."FactTaxiTrip"
WHERE "PickupDateKey" >= 20220301 AND "PickupDateKey" < 20220401;
```

Trong DAX Query View, đối chiếu với KPI của D2 ở cùng kỳ.

```dax
EVALUATE
CALCULATETABLE(
    ROW("Trips", [Trip Detail Count],
        "Gross", [Trip Detail Gross],
        "Net", [Trip Detail Net]),
    dim_month[year_month] = "2022-03"
)
```

</details>

### Phạm vi xác nhận

- Đã chạy lại 167 truy vấn DAX và đối chiếu **1.138/1.138** giá trị với bộ kết quả PostgreSQL lưu ngày 24/12/2026. Tám truy vấn bổ sung trên bản sạch kiểm tra mốc công bố, số liệu Import, phạm vi tháng, ngày, quận và chuyến mẫu đều thành công.
- Power BI Desktop đã mở lại PBIP và PBIX từ bản sạch. Cả hai đều tải đủ năm thẻ KPI và các biểu đồ trên P1. PBIX do Desktop xuất qua kiểm tra CRC, có DataModel và không giữ tháng thử trên D2. **254/254** tệp JSON của báo cáo khớp PBIP sau khi chuẩn hóa `pageBinding.acceptsFilterContext = Default` mà PBIX lược bỏ ở D1 và D2. SHA-256 của PBIX là `6bf4f2ac9b3726ea2db62eecbf86e83e5db36d9030e876abe40ad656c226161c`.
- Dùng chuột mở D2 từ P1.1 trong PBIP và P1.3 trong PBIX. Cả hai lần đều nhận đúng tháng 03/2022, tải đủ ba KPI cùng bảng chuyến. Đã xác nhận trường tháng ở P4.1, P5.3 và D1.1 bằng định nghĩa báo cáo. Chưa thử bằng chuột tất cả các đường vào, nút đặt lại hoặc mọi tổ hợp bộ lọc. Bản đồ P3 hiển thị kèm cảnh báo sắp ngừng hỗ trợ. Chưa làm mới toàn bộ mô hình hoặc xuất bản lên Power BI Service.
- Đã tạo view trên kho cục bộ bằng SQL và đối chiếu phần SELECT với mã dbt sau khi thay các tham chiếu bảng. Chưa chạy lại toàn bộ pipeline dbt. D2 cần kết nối tới `localhost:5433/DW_DB` và quyền đọc view cùng các bảng nguồn. Truy vấn đầu tiên cho cả tháng mất khoảng một phút trên máy thử. Có thể lọc thêm ngày. Mốc công bố và các trang tổng hợp dùng Import, vì vậy có thể lệch với D2 sau một lần ETL cho đến khi làm mới mô hình.

---

## Hồ sơ đối soát phiên bản 2.0

> Các mục 1–8 dưới đây lưu kết quả trước khi bổ sung D2. Số lượng thành phần, cách điều hướng, bộ lọc và mã SHA-256 trong phần này thuộc bản cũ. Dùng [kết quả phiên bản 2.1](#v21) để kiểm tra bản hiện tại.

**Kết quả sau sửa.** Đã sửa KPI trạng thái P5, lỗi tải biểu đồ 5.1 và chênh lệch giữa tổng với chi tiết P2. Cả **1.138/1.138 giá trị** trong bộ đối chiếu chính khớp PostgreSQL ở ngưỡng đã đặt. Mục 6 ghi rõ các khác biệt còn giữ, mục 8 tách kiểm thử giao diện khỏi kiểm thử dữ liệu.

| Mục cần xem | Kết quả chính |
| --- | --- |
| [Nguồn và phạm vi](#nguon) | 36/36 tệp khớp mã SHA-256 và số dòng. Kho chứa 108.870.632 bản ghi, báo cáo phân tích 108.869.708 chuyến. |
| [Đối soát SQL và DAX](#dulieu) | 972 ô theo tháng, 61 ô năm và tổng, 105 ô theo tuyến, biểu phí, khu vực và vận hành. |
| [Thiết kế từng trang](#thietke) | Phân biệt đúng chức năng, thay đổi có chủ đích, sai khác và phần chưa quan sát được. Mã biểu đồ dẫn đến JSON thực tế. |
| [Bộ lọc và OLAP](#loc) | Kiểm tra 27 slicer, 5 nhóm đồng bộ, 50 bookmark, 82 nút gọi bookmark, drill-down, roll-up và drill-through. |
| [Màu và tooltip](#mau) | 216/216 giá trị T1 theo tháng khớp. Kiểm tra riêng màu tăng, giảm, thiếu kỳ và trường hợp lệch ngày. |
| [Kết quả sau sửa](#ton) | Lỗi đã xử lý, phương án hiển thị thay thế và giới hạn kiểm thử. |
| [Phụ lục số liệu](#phuluc) | 36 tháng, 36 tệp nguồn, hai ma trận 7×24, Top tuyến, biểu phí, các khu vực và bộ lọc mẫu. |
| [Cách tái kiểm](#laplai) | SQL và DAX mẫu, quy tắc đối chiếu, danh sách kiểm thử Desktop. |

<a id="nguon"></a>

## 1. Nguồn, phiên bản và phạm vi

- [Báo cáo PBIX](../../dashboard/dashboard.pbix) · [Dự án PBIP](../../dashboard/dashboard.pbip) · [Các trang PBIR](../../dashboard/dashboard.Report/definition/pages/) · [Bookmark](../../dashboard/dashboard.Report/definition/bookmarks/).
- [Quan hệ giữa các bảng](../../dashboard/dashboard.SemanticModel/definition/relationships.tmdl) · [Công thức DAX thực thi](../../dashboard/dashboard.SemanticModel/definition/tables/_Measures.tmdl) · [Bộ lọc cấp báo cáo](../../dashboard/dashboard.Report/definition/report.json).
- [Đặc tả thiết kế v2.0](../BI_DASHBOARD_DESIGN_SPEC.md) · [Sáu bản thiết kế tham chiếu](../dashboard_mockups/) · [Bảng màu thiết kế](../powerbi_theme_nyc_yellow_taxi.json).
- [Truy vấn nghiệp vụ](../../sql/acceptance_queries.sql) · [Kết quả CB và MR](../../reports/b03/results/) · [Đối soát tệp nguồn](../../reports/b04/reconciliation_by_file.csv) · [Báo cáo kiểm tra chất lượng](../B04_BAO_CAO_STAGING_DQ.md).

Đã chạy **167 truy vấn DAX chỉ đọc** trên bản sao dự án sau sửa trong Power BI Desktop. Đối chứng là các kết quả PostgreSQL chỉ đọc ở các lược đồ `dds`, `mart`, `meta` đã lưu ngày 24/12/2026, cùng kỳ với lần kiểm tra trước. Mô hình dùng Import. Chưa chạy Refresh toàn bộ hoặc xuất bản lên Power BI Service.

**Đối chiếu tệp.** PBIX do Power BI Desktop xuất đã qua kiểm tra CRC và có DataModel. Trong 348 tệp JSON định nghĩa báo cáo, 347 tệp trùng sau khi đọc JSON. Ở D1, PBIP ghi rõ `acceptsFilterContext = Default`, PBIX lược bỏ giá trị mặc định. Sau khi chuẩn hóa trường này, 348/348 tệp khớp.

SHA-256 của PBIX đã kiểm tra là `6f6c775ddead88c79f109674223708c91c63197067edfc2abd0fd94129ad8a86`.

### 1.1. Vì sao các trang có số tổng khác nhau?

| Phạm vi | Bản ghi | Tiền gộp (USD) | Doanh thu thuần (USD) | Cách sử dụng |
| --- | ---: | ---: | ---: | --- |
| Toàn bộ 36 tệp và Fact | 108.870.632 | 2.558.482.028,00 | 2.571.195.047,14 | Đối soát dữ liệu nạp, manifest và KPI số dòng P5 |
| Năm đón khách 2021–2023 | 108.869.708 | 2.558.458.899,53 | 2.571.171.264,54 | Tổng phân tích khi chưa chọn thêm quận, hãng hoặc ngày |
| Ngoài kỳ hoặc không xác định | 924 | 23.128,47 | 23.782,60 | Kho vẫn giữ để truy vết |
| Trong kỳ, chỉ khu vực có `is_nyc_zone = true` | 107.547.927 | — | 2.524.486.963,62 | Phạm vi đón của KPI và bản đồ P3. P2.2 và P2.3 đã bỏ điều kiện này. |
| Trong kỳ, khu vực ngoài tập trên | 1.321.781 | — | 46.684.300,92 | Nhóm Unknown đã được tính vào cả tổng và chi tiết P2. Bản đồ P3 cần tọa độ hợp lệ. |

**924 bản ghi ngoài kỳ** gồm 900 bản ghi năm quy ước 1900, 16 bản ghi năm 2020, 6 bản ghi năm 2024, 1 bản ghi năm 2028 và 1 bản ghi năm 2029. Đối chiếu thêm tại [CB08](../../reports/b03/results/CB08.csv). Tháng trong tên tệp nguồn và tháng đón khách có thể khác nhau.

**Doanh thu thuần** trong dự án là tổng `TotalAmount` của các dòng thỏa `IsAmountUsable`. Số tiền của phần bị loại bằng gộp trừ thuần, bằng **−12.712.365,01 USD** trong kỳ. Việc loại các khoản âm có thể làm thuần cao hơn gộp. Mẫu số của doanh thu bình quân là **108.070.506** chuyến hợp lệ về tiền. Có 799.202 chuyến trong kỳ bị loại khỏi mẫu số này.

**Số khách và chất lượng.** Tổng 146.356.647 là lượt khách có ghi nhận. Có 4.156.354 chuyến thiếu số khách. Trong kỳ có 2.508.779 chuyến gắn cờ DQ, tỷ lệ sạch 97,6956%. Toàn kho có 2.509.685 chuyến gắn cờ, gồm 906 dòng ngoài kỳ. Đếm lỗi ép kiểu ở quarantine và gắn cờ nghiệp vụ là hai phép đo riêng.

**Đón và trả.** A3 và A4 xét ngày của từng vai trò. Toàn kỳ có 108.869.708 lượt đón và 108.869.330 lượt trả. Trong phạm vi `is_nyc_zone` có 107.547.927 lượt đón và 107.595.774 lượt trả. Không dùng chênh lệch này để kết luận có bản ghi bị mất khi nạp.

### 1.2. Từ kho đến chỉ số Power BI

| Nguồn PostgreSQL | Phạm vi và cách tính | Trang |
| --- | --- | --- |
| `dds."FactTaxiTrip"` | Số dòng, lượt khách, tiền gộp, tiền đủ điều kiện, cờ DQ, khu vực, hãng và giờ. Là nguồn đối chứng độc lập với Mart. | Kiểm tra toàn kho và các ca lọc |
| A1 · `mart.agg_trip_daily` | Ngày đón × khu vực × hãng. Chuyến, khách, tiền, cấu phần cước, chất lượng. Doanh thu/chuyến dùng tổng tiền hợp lệ chia số chuyến hợp lệ. | P1, P2, P5.3, D1, T1 |
| A2 · `mart.agg_trip_hourly` | Ngày đón × giờ × khu vực × hãng. Chuyến và tiền theo giờ. | P3.3 |
| A3 · `mart.agg_zone_activity` | Vai trò × ngày × giờ × khu vực × hãng. Dòng ròng bằng trả trừ đón. | P3, D1 |
| A4 · `mart.agg_rhythm` | Vai trò × ngày × giờ. Dùng kiểm tra độc lập ma trận khi không giới hạn quận hoặc hãng. | Đối chứng P3.2 |
| A5 · `mart.agg_trip_profile` | Tháng × biểu phí × nhóm khách × cự ly × thanh toán. Tip chia theo cơ sở cước hợp lệ. Tốc độ bằng tổng dặm hợp lệ × 3.600 chia tổng giây hợp lệ. | P4.2–4.4 |
| A6 · `mart.agg_route_monthly` | Tên bảng giữ hậu tố monthly nhưng có khóa ngày đón và hãng. Đếm tuyến, doanh thu, tốc độ và điểm đến. | P3.4, D1.3 |
| A7 · `mart.agg_payment_monthly` | Có ngày đón, khu vực, hãng và loại thanh toán. Tỷ trọng thẻ chia số chuyến thẻ cho mọi hình thức thanh toán trong ngữ cảnh. | P4.1, D1.4 |
| `meta` | `file_manifest`, `v_pipeline_run_summary`, `pipeline_step_run`, `etl_watermark`, `dq_rule_config`. Phạm vi theo lần chạy hoặc tệp. | P5 |

<a id="dulieu"></a>

## 2. Kết quả đối chiếu trực tiếp SQL và DAX

Số đếm và nhãn so chính xác. Sai số tuyệt đối tối đa cho tổng tiền là 0,005 USD, cho tỷ lệ và bình quân là 0,00000001 theo đơn vị gốc. Giá trị trống chỉ khớp khi hai bên đều thiếu kỳ hoặc thiếu dữ liệu. Các bảng dưới đây làm tròn sau khi so sánh.

| Nhóm kiểm tra | Cách đếm | Khớp | Lệch |
| --- | --- | ---: | ---: |
| P1–P4 theo tháng | 36 tháng × 27 chỉ tiêu | 972/972 | 0 |
| Năm và toàn kỳ | 3 năm × 15 chỉ tiêu và 16 chỉ tiêu toàn kỳ | 61/61 | 0 |
| P3 · Top 10 tuyến | Số chuyến, tốc độ, doanh thu/chuyến | 30/30 | 0 |
| P4 · 7 biểu phí | Số chuyến, tốc độ, tỷ lệ tip, doanh thu/chuyến | 28/28 | 0 |
| D1 · 5 khu vực có dữ liệu | Tên, chuyến, đón, trả, ròng, thuần, thuần/chuyến, chuyến theo thanh toán | 40/40 | 0 |
| P5 · Vận hành | Số lần chạy, lần thành công, tệp công bố, dòng Fact, quarantine, thời lượng nạp tăng gần nhất, quy tắc DQ | 7/7 | 0 |
| **Tổng** | **Các ô có giá trị đối chứng, gồm cả ô thiếu kỳ hợp lệ** | **1.138/1.138** | **0** |

Các phép thử bên dưới có thể dùng lại cùng chỉ tiêu, nên không cộng dồn vào 1.138. Ví dụ, 216 giá trị trên tooltip T1 đã được so riêng với dữ liệu tháng. Không suy rộng mẫu kiểm tra thành xác nhận mọi dòng hoặc mọi tổ hợp bộ lọc. Trong 167 truy vấn có 143 ca kế thừa, 13 ca bổ sung cho các lỗi, 5 ca kiểm tra hai ví dụ DAX trong đặc tả, nhãn P4, nhãn D1, chuỗi thời lượng DQ và 6 ca so sánh phạm vi D1.3 trước và sau khi truyền tuyến. Kiểm tra tĩnh đã xác nhận 287 visual không trùng tên tham chiếu trong từng truy vấn, 50 bookmark, 82 nút, 27 slicer, 5 nhóm đồng bộ và 6 liên kết T1.

### 2.1. Theo năm đón khách

| Kỳ | Chuyến | Lượt khách | Gộp (USD) | Thuần (USD) | Chuyến đủ điều kiện | USD/chuyến | DQ sạch |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2021 | 30.903.958 | 42.003.485 | 608.694.389,11 | 609.194.574,79 | 30.756.354 | 19,81 | 98,1404% |
| 2022 | 39.655.622 | 53.646.327 | 859.385.616,42 | 862.623.535,23 | 39.393.501 | 21,90 | 97,9529% |
| 2023 | 38.310.128 | 50.706.835 | 1.090.378.894,00 | 1.099.353.154,52 | 37.920.651 | 28,99 | 97,0705% |
| Toàn kỳ | 108.869.708 | 146.356.647 | 2.558.458.899,53 | 2.571.171.264,54 | 108.070.506 | 23,79 | 97,6956% |

| Kỳ | Chuyến A2 | Đón A3 | Trả A3 | Nhịp độ đón | Hồ sơ A5 | Tuyến A6 | Thanh toán A7 | Thẻ tín dụng |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2021 | 30.903.958 | 30.903.958 | 30.903.465 | 30.903.958 | 30.903.958 | 30.903.958 | 30.903.958 | 72,74% |
| 2022 | 39.655.622 | 39.655.622 | 39.655.662 | 39.655.622 | 39.655.622 | 39.655.622 | 39.655.622 | 75,87% |
| 2023 | 38.310.128 | 38.310.128 | 38.310.203 | 38.310.128 | 38.310.128 | 38.310.128 | 38.310.128 | 77,93% |
| Toàn kỳ | 108.869.708 | 108.869.708 | 108.869.330 | 108.869.708 | 108.869.708 | 108.869.708 | 108.869.708 | 75,71% |

Theo từng năm, số chuyến, khách, gộp, thuần, mẫu số tiền hợp lệ, số chuyến gắn cờ DQ, lượt đón JFK và số chuyến thẻ tín dụng ở Fact đều khớp các tổng tương ứng từ Mart. Số chuyến thiếu khách toàn kỳ là chỉ tiêu thứ 16 của nhóm tổng.

### 2.2. Hai biểu đồ phân rã doanh thu P2

- **MR02.** Tháng 5/2023 đạt 102.566.426,05 USD. Tháng 6 đạt 96.562.924,78 USD. Chênh lệch **−6.003.501,27 USD**, tương ứng **−5,85%**. Tổng 7 thành phần khớp đến cent ở cả trạng thái mặc định và chọn 2023. Cùng phép tính cho 2021 là **+16,21%**, cho 2022 là **−1,62%**.
- **MR03.** Doanh thu thuần mỗi chuyến hợp lệ tăng **7,093273 USD** từ 2022 sang 2023. Tổng phân rã DAX lệch SQL dưới 0,000000000001 USD/chuyến. Dòng điều chỉnh là phần dư để các thành phần khớp biến động tổng.
- MR02 dùng năm gần nhất trong tập được chọn. Cộng tháng 5 và tháng 6 của cả ba năm rồi lấy chênh lệch cho kết quả **+403.001,09 USD**, không cùng phép tính với MR02 mặc định.

| Cấu phần | MR02 · T6 trừ T5/2023 (USD) | MR03 · 2023 trừ 2022 (USD/chuyến) |
| --- | ---: | ---: |
| Fare | −4.106.573,16 | 4,903910 |
| Tip | −795.644,76 | 0,789815 |
| Extra | −319.796,44 | 0,564824 |
| MTA+Improvement | −308.009,55 | 0,679044 |
| Tolls+Airport | −118.843,91 | 0,102307 |
| Congestion | −482.820,25 | −0,000702 |
| Khác & Điều chỉnh | 128.186,80 | 0,054074 |
| **Tổng theo số gốc** | −6.003.501,27 | 7,093273 |

### 2.3. Kiểm tra trực tiếp ngày, giờ, hãng và khu vực

Các ca Manhattan lúc 17 giờ so sánh A2 với Fact qua khóa thời gian. Các ca JFK so sánh với Fact theo ngày đón và khóa khu vực 132. A1 dùng cho doanh thu cả ngày, nên không đối chiếu trực tiếp A1 cả ngày với A2 một giờ.

| Khu vực | Ngày | Giờ | Hãng | SQL chuyến | DAX chuyến | SQL thuần (USD) | DAX thuần (USD) |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: |
| Manhattan | 01/05/2023 | 17h | CMT | 1.656 | 1.656 | 41.369,02 | 41.369,02 |
| Manhattan | 02/05/2023 | 17h | CMT | 1.877 | 1.877 | 46.633,16 | 46.633,16 |
| Manhattan | 01/05/2023 | 17h | VeriFone | 4.433 | 4.433 | 113.047,02 | 113.047,02 |
| Manhattan | 02/05/2023 | 17h | VeriFone | 5.000 | 5.000 | 130.726,25 | 130.726,25 |
| JFK Airport | 01/06/2023 | Cả ngày | CMT | 1.254 | 1.254 | 102.381,98 | 102.381,98 |
| JFK Airport | 01/06/2023 | Cả ngày | VeriFone | 4.310 | 4.310 | 341.433,94 | 341.433,94 |

Ngày 01/06/2023 tại JFK có 5.564 lượt đón, 1.534 lượt trả, dòng ròng −4.030 và doanh thu thuần 443.815,92 USD. Các đếm theo ngày, giờ, tuyến và thanh toán khớp cùng phạm vi đón. Ngày 01/05/2023 tại Manhattan, CMT cả ngày có 23.510 chuyến và 547.582,75 USD. Lúc 17 giờ, số tương ứng là 1.656 và 41.369,02 USD.

<a id="thietke"></a>

## 3. Đối chiếu thiết kế theo từng trang

### 3.1. Các nhận định đã kiểm tra và đính chính

Cột giữa lưu nhận định **trước khi đính chính** để truy vết. Cột cuối là căn cứ cập nhật [đặc tả v2.0](../BI_DASHBOARD_DESIGN_SPEC.md). Các số thập phân trong ví dụ được làm tròn sau khi đối chiếu.

| Trang | Nhận định trước đính chính | Đối chiếu và kết luận |
| --- | --- | --- |
| P1 | Đỉnh tháng 10/2022 khoảng 3,68 triệu chuyến, năm 2023 số chuyến giảm 3,4% nhưng doanh thu tăng 27,4%. | **Khớp khi làm tròn.** Đỉnh 3.675.384 chuyến. Năm 2023 ghi nhận 38.310.128 chuyến và 1.099.353.154,52 USD thuần. |
| P1 | Toàn kho sạch 97,70%. | **Đã tách hai phạm vi.** Báo cáo theo năm đón đạt 97,6956% và làm tròn thành 97,70%. Tính trên 108.870.632 dòng Fact với 2.509.685 dòng gắn cờ, tỷ lệ sạch là 97,69% khi làm tròn hai chữ số. |
| P2 | Mức tăng bình quân 7,09 USD/chuyến, trong đó cước cơ bản đóng góp 4,90 USD, xấp xỉ 69,1%. | **Khớp phân rã** theo số đo MR03. Phép cộng các thành phần không tự chứng minh quan hệ nhân quả của chính sách giá. |
| P2 | Tháng 6/2023 giảm doanh thu do ít ngày và ít chuyến bình quân ngày, mức thu bình quân mỗi chuyến ổn định. | **Khớp.** Tháng 5 có 31 ngày và 3.513.664 chuyến, tháng 6 có 30 ngày và 3.307.259 chuyến. Doanh thu mỗi chuyến hợp lệ tương ứng 29,47 và 29,48 USD. |
| P3 | Upper East Side South khoảng 5,20 triệu, JFK 4,93 triệu, LaGuardia 3,25 triệu lượt đón. | **Đã sửa số LaGuardia.** Cùng điều kiện năm 2021–2023, A3 và DAX trả 5.204.286, 4.932.654 và **3.075.836** lượt tương ứng. LaGuardia làm tròn thành 3,08 triệu. |
| P3 | Đỉnh đón khách vào thứ 5 và thứ 6 lúc 18–19 giờ. | **Đã cập nhật thứ hạng.** Tại 18h, ba ô cao nhất là thứ 5 với 1.228.385, thứ 4 với 1.223.769 và thứ 6 với 1.193.305 lượt. Ma trận trả khách có đỉnh khác. |
| P3 | Cả 8 tuyến đầu thuộc Upper East Side và Midtown, tốc độ 6–8 mph, thu 12–14 USD/chuyến. | **Đã đính chính tuyến và khoảng giá trị.** Hạng 7 và 8 là hai chiều Lincoln Square East ↔ Upper West Side South. Dải thực của 8 tuyến là 6,04–8,41 mph và 11,70–14,52 USD/chuyến. |
| P4 | Thẻ tín dụng khoảng 75,7%, cuối 2023 gần 80%. Tiền mặt 19,1%. | **Tỷ trọng toàn kỳ khớp, đã sửa mốc cuối kỳ.** Thẻ chiếm 68,22% tháng 01/2021, cao nhất 79,26% tháng 02/2023 và 76,25% tháng 12/2023. Xu hướng có dao động. |
| P4 | Khách đi một mình chiếm 71,3%, khoảng 42,55 triệu chuyến dài 0–2 dặm. | **Khớp khi xác định đúng dải.** 77.583.609 chuyến một khách chiếm 71,26%. Trong đó 42.552.068 chuyến có cự ly lớn hơn 0 và không quá 2 dặm. Thêm 1.037.488 chuyến đúng 0 dặm thuộc nhóm riêng. |
| P4 | Standard rate đứng đầu về tỷ lệ tip, Nassau or Westchester nhanh nhất. | **Đúng trong 5 nhóm hiển thị.** Nếu giữ Group ride, mức 42,68 mph và tỷ lệ tip 255,69% sẽ thay đổi nhận định. Phụ lục G liệt kê cả 7 nhóm. |
| P5 | 3/3 lần chạy thành công, 36/36 tệp, nạp gần nhất khoảng 42,3 phút và 26 quy tắc. | **Khớp** với meta ở phạm vi không lọc. Đã bổ sung nguồn A1 cho 5.3 bên cạnh 5 nguồn meta. |
| D1 | JFK có dòng ròng khoảng −3,68 triệu, doanh thu 333,5 triệu USD và bình quân 68,60 USD/chuyến. | **Khớp.** SQL và DAX còn khớp đủ 24 giờ cho cả đón và trả. Từ 14h đến hết 23h có 3.162.349 lượt đón, đỉnh lúc 16h với 339.931 lượt. Chưa đối chiếu với lịch hạ cánh để xác nhận nguyên nhân. |

### 3.2. Thành phần và tương tác

**Khớp** nghĩa là có bằng chứng cho tiêu chí ghi trên dòng. **Khác thiết kế** diễn tả một khác biệt có thể quan sát từ cấu hình. **Đã điều chỉnh** áp dụng cho phương án đã chọn có chủ đích. **Cần xem** là chi tiết không thể xác nhận đầy đủ từ dữ liệu và JSON.

| Trang | Khung cấu hình | Slicer | Vai trò |
| --- | ---: | ---: | --- |
| P1 · Tổng quan | 46 | 5 | CB01, CB08, MR04 |
| P2 · Doanh thu & Giá | 49 | 5 | CB02, MR02, MR03, MR05B |
| P3 · Không gian & Tuyến | 49 | 8 | CB02 theo giờ, CB04, CB06, CB07, MR05, MR05B_GIO |
| P4 · Hành vi & Biểu phí | 42 | 3 | CB03, CB05, MR01 |
| P5 · Giám sát ETL | 44 | 3 | Vận hành, chất lượng và lịch sử nạp |
| D1 · Chi tiết Khu vực | 43 | 3 | Drill-through từ P2 hoặc P3 |
| T1 · Tooltip Tháng | 14 | 0 | Sáu KPI theo ngữ cảnh |
| **Tổng** | **287** | **27** | Gồm nút, chữ, thẻ, đối tượng ẩn và biểu đồ |

P1–P5 và D1 đều dùng khung 1.600 × 900. Các thẻ KPI dùng loại `card` thay cho New Card trong đặc tả. Một số trang có thêm thẻ phụ để hiển thị trạng thái bộ lọc hoặc chú thích.

#### P1 · Tổng quan

| Mã và cấu hình | Đặc tả và triển khai thực tế | Đánh giá |
| --- | --- | --- |
| [KPI](../../dashboard/dashboard.Report/definition/pages/387ad7740016496eb658/visuals/687a2b8f145b06767b51/visual.json) | 5 thẻ từ A1 gồm chuyến, khách, thuần, bình quân mỗi chuyến và DQ sạch. | Khớp dữ liệu. Khi không có chuyến, DQ sạch để trống. |
| [1.1](../../dashboard/dashboard.Report/definition/pages/387ad7740016496eb658/visuals/08d48902567f1372e7a3/visual.json) | Cột chuyến hoặc khách, Năm → Quý → Tháng → Ngày. Đỉnh số chuyến tháng 10/2022 là 3.675.384. | Có đường bình quân động theo lựa chọn. Toàn kỳ bình quân 3.024.158,56 chuyến/tháng. |
| [1.2](../../dashboard/dashboard.Report/definition/pages/387ad7740016496eb658/visuals/bb058e3d961b55149481/visual.json) | Đường so sánh ba năm theo tháng, có T1. Nhận quận, bỏ tương tác từ slicer năm, tháng và bảng năm. | Giữ ba năm để đối chiếu. Đường 2021 màu xám nét đứt. |
| [1.3](../../dashboard/dashboard.Report/definition/pages/387ad7740016496eb658/visuals/fcc6c2655fe684805315/visual.json) | Cột tăng trưởng MoM chuyển giữa doanh thu và chuyến. Tính lại từ 36 tháng. | Khớp dấu và màu tăng giảm. Tháng đầu thiếu kỳ trước. |
| [1.4a](../../dashboard/dashboard.Report/definition/pages/387ad7740016496eb658/visuals/0e3bef3fdbeb4cf59198/visual.json) | Donut tỷ lệ sạch và tỷ lệ có cờ. | Sạch 97,6956%, có cờ 2,3044%. Tắt số giữa vòng để tránh cắt chữ ở chế độ vừa trang. |
| [1.4b](../../dashboard/dashboard.Report/definition/pages/387ad7740016496eb658/visuals/283d4887832205218dfd/visual.json) | Bảng năm gồm chuyến, gộp, thuần, phần bị loại và tỷ lệ hợp lệ. Chọn năm lọc 1.1, 1.3 và giữ 1.2. | Có thanh vàng SVG so sánh doanh thu thuần. Cuộn ngang để đọc đủ cột. |

#### P2 · Doanh thu và giá cước

| Mã và cấu hình | Đặc tả và triển khai thực tế | Đánh giá |
| --- | --- | --- |
| [KPI](../../dashboard/dashboard.Report/definition/pages/a2b00000000000000002/visuals/c437aa7cba981485e265/visual.json) | 4 thẻ phân tích gồm thuần, bình quân/chuyến, cước/dặm và chênh lệch tháng 5–6. Cước bình quân 4,676859 USD/dặm. | Khớp số liệu. Chọn ngày bằng danh sách thả xuống trong bảng nâng cao thay cho Between. |
| [2.1a](../../dashboard/dashboard.Report/definition/pages/a2b00000000000000002/visuals/21ce2b8380522fda174c/visual.json) | Waterfall MR03, 2022 → 2023, theo quận và hãng. Không nhận năm, tháng, ngày từ các slicer. | Khớp tổng phân rã. Tăng xanh, giảm đỏ như MR02. |
| [2.1b](../../dashboard/dashboard.Report/definition/pages/a2b00000000000000002/visuals/b0a588fb2acec97e1f87/visual.json) | Waterfall MR02 và KPI cùng dùng đủ tháng 5–6 của năm chọn gần nhất. Chuyển bằng bookmark. | Khớp tổng. Hai waterfall cùng vị trí, chỉ một biểu đồ hiện tại một thời điểm. |
| [2.2](../../dashboard/dashboard.Report/definition/pages/a2b00000000000000002/visuals/a6b1c0f7a7d34fb13890/visual.json) | Thanh chồng theo quận và hãng, Quận → Khu vực, gồm Unknown. | Khớp cả 7 nhóm và tổng 2.571.171.264,54 USD. Chi tiết giờ xem P3.3. |
| [2.3](../../dashboard/dashboard.Report/definition/pages/a2b00000000000000002/visuals/ff021e4e8a2589675a9e/visual.json) | Ma trận nhiệt Quận → Khu vực và Năm → Tháng, tooltip T1, drill-through tới D1. | Tổng gồm Unknown. Nhấn tháng 5–6 bằng màu chữ trên nền nhiệt thay cho viền riêng. |

#### P3 · Không gian, nhịp độ và tuyến

| Mã và cấu hình | Đặc tả và triển khai thực tế | Đánh giá |
| --- | --- | --- |
| [KPI](../../dashboard/dashboard.Report/definition/pages/a3b00000000000000003/visuals/272d8506ba904c7b9914/visual.json) | Đón, trả, giờ cao điểm và tuyến đứng đầu. Ba KPI đầu áp điều kiện khu vực, KPI tuyến áp điều kiện tuyến. | Đón 107.547.927, trả 107.595.774, giờ đón cao điểm 18h. Tuyến đầu 743.520 chuyến. |
| [3.1](../../dashboard/dashboard.Report/definition/pages/a3b00000000000000003/visuals/fc829fda46f844e9588f/visual.json) | Bản đồ dùng tọa độ tâm khu vực, kích thước theo vai trò đón/trả, màu theo mật độ. | Map chuẩn đã tải nền và bong bóng trong Desktop. Có cảnh báo sắp ngừng hỗ trợ. Chưa chuyển sang Azure Maps do giới hạn tài khoản và quyền. |
| [3.2](../../dashboard/dashboard.Report/definition/pages/a3b00000000000000003/visuals/be9e68aabb638f79a02f/visual.json) | Ma trận 7 thứ × 24 giờ, Khung giờ → Giờ. DAX Rhythm Trips đọc A3 để giữ tác động của quận và hãng. | Khác nguồn trong thiết kế. Đối chứng độc lập với A4 đúng 168/168 ô đón và 168/168 ô trả khi bỏ lọc quận, hãng. |
| [3.3](../../dashboard/dashboard.Report/definition/pages/a3b00000000000000003/visuals/44743983c1c0c01fcebe/visual.json) | Biểu đồ vùng theo giờ, tách quận và chuyển giữa chuyến hoặc doanh thu A2. | Khớp cấu hình. Ca Manhattan theo ngày, giờ và hãng khớp Fact. |
| [3.4](../../dashboard/dashboard.Report/definition/pages/a3b00000000000000003/visuals/110e14bcaf7c15015607/visual.json) | Bảng xếp hạng có thanh ngang SVG theo số chuyến, chấm tròn tốc độ và hình thoi USD/chuyến. Cột điểm đón giữ ZoneLabel để vào D1. | Có cột số riêng cho hai chỉ tiêu. Thanh chuẩn hóa theo tuyến cao nhất, hai dấu dùng thang 0–60 mph và 0–150 USD/chuyến. Có Top 5, 8, 10, 15, 20. |

#### P4 · Hành vi và biểu phí

| Mã và cấu hình | Đặc tả và triển khai thực tế | Đánh giá |
| --- | --- | --- |
| [KPI](../../dashboard/dashboard.Report/definition/pages/a4b00000000000000004/visuals/78d55d9dbde77718ef16/visual.json) | 4 thẻ hiển thị tip, tốc độ, tỷ trọng thẻ và chỉ số ghép cự ly với số khách. A5 và A7 có phạm vi khác nhau. | Toàn kỳ lần lượt 22,8327%, 12,0119 mph, 75,7077%, 3,4531 dặm và 1,4256 khách. |
| [4.1](../../dashboard/dashboard.Report/definition/pages/a4b00000000000000004/visuals/abdd59a2ed4c1a4d506b/visual.json) | Cột chồng 100% theo thanh toán A7, trục Tháng → Quận. | Đã điều chỉnh theo lựa chọn của người dùng để T1 nhận đúng tháng. Đặc tả ban đầu dùng biểu đồ vùng 100%. |
| [4.2](../../dashboard/dashboard.Report/definition/pages/a4b00000000000000004/visuals/fcaaafe5ac51b3c8b75c/visual.json) | Scatter tip và tốc độ, loại Group ride và nhóm không xác định. Có tương tác lọc 4.3 và 4.4. | Hai đường là trung bình cộng các nhóm đang hiển thị. Năm nhóm cho 18,8467% và 21,5760 mph. Khi thu hẹp tập kiểm thử, các mốc đổi thành 22,2048% và 15,9257 mph. |
| [4.3](../../dashboard/dashboard.Report/definition/pages/a4b00000000000000004/visuals/af57a80d4b7f86f6e6e8/visual.json) | Treemap Nhóm khách → Biểu phí → Dải cự ly. | Khớp phân cấp. Tổng theo biểu phí và cự ly khớp 4/4 nhóm khách. |
| [4.4](../../dashboard/dashboard.Report/definition/pages/a4b00000000000000004/visuals/9657b882f37a3b4d307f/visual.json) | Xếp hạng tốc độ, màu đỉnh động. Dùng định dạng động [Speed with Revenue] cho nhãn USD/chuyến, giữ giá trị tốc độ dạng số. | Đỉnh của 5 nhóm hiển thị là Nassau or Westchester. Giữ tooltip để đọc chi tiết. |

#### P5 · Giám sát ETL và chất lượng

| Mã và cấu hình | Đặc tả và triển khai thực tế | Đánh giá |
| --- | --- | --- |
| [KPI](../../dashboard/dashboard.Report/definition/pages/a5b00000000000000005/visuals/53db8c62fd2b6f9f687a/visual.json) | 5 thẻ vận hành. Kết quả 3/3 lượt chạy thành công, 36/36 tệp đã công bố, 108.870.632 dòng, 42,30 phút gần nhất, 26 quy tắc. | Đã sửa. SUCCESS trả 3 / 3 PASS. Lọc trạng thái không có bản ghi cho 0 thành công, 0 lượt chạy và nhãn trung tính. Xem mục 8.3. |
| [5.1](../../dashboard/dashboard.Report/definition/pages/a5b00000000000000005/visuals/a0c3f3039262d44b3521/visual.json) | Thanh ngang theo Pipeline → Lượt chạy → Block → File ID, mặc định ở Block. Chú giải theo lượt chạy. | Đã tách hai trường run_id. Chú giải dùng run_series để phân biệt bước DQ của lượt 3, giữ nguyên run_id gốc để lọc. Biểu đồ đã tải thành công. |
| [5.2](../../dashboard/dashboard.Report/definition/pages/a5b00000000000000005/visuals/c37d9a23d20dcc571d35/visual.json) | Timeline 36 tệp, nguồn schema, mã kiểm tra tệp và hai đường mốc 25,5 và 34,5. | Có đủ mốc đổi schema và chuyển nạp tăng. Số tệp và trạng thái khớp manifest. |
| [5.3](../../dashboard/dashboard.Report/definition/pages/a5b00000000000000005/visuals/6742ba3c44a5ab22b637/visual.json) | Biểu đồ DQ từ dữ liệu chuyến A1, Năm → Tháng. Độc lập các slicer ETL. | Khớp tỷ lệ năm tính lại có trọng số 3/3. Không diễn giải là tỷ lệ lỗi của riêng một lần chạy. |
| [5.4a](../../dashboard/dashboard.Report/definition/pages/a5b00000000000000005/visuals/002f40295a0deef668c2/visual.json) | Bảng lịch sử chạy, pipeline, trạng thái, số bước và thời lượng. | Đã thêm nền theo trạng thái cùng màu chữ. Chọn từng dòng lọc đúng 5.1. Nền áp dụng cho ô bảng. |
| [5.4b](../../dashboard/dashboard.Report/definition/pages/a5b00000000000000005/visuals/7f6bef319afdf43d1ed6/visual.json) | Thẻ watermark dùng Watermark Status Text. | Có thành phần. Chưa xác nhận trạng thái sau một đợt nạp mới. |

#### D1 · Chi tiết khu vực và T1 · Tooltip tháng

| Mã và cấu hình | Đặc tả và triển khai thực tế | Đánh giá |
| --- | --- | --- |
| [D1.0](../../dashboard/dashboard.Report/definition/pages/d1b00000000000000006/visuals/bb795f6fd5b2cf98a6c7/visual.json) | Tiêu đề theo ZoneLabel, 5 thẻ đón, trả, ròng, thuần, bình quân và chân trang mật độ. | 266 khóa có 266 nhãn riêng, trong khi ZoneName chỉ có 263 tên. Nhãn riêng tránh gộp hai vùng Corona. |
| [D1.1](../../dashboard/dashboard.Report/definition/pages/d1b00000000000000006/visuals/897f585aff54eec49eed/visual.json) | Biểu đồ vùng số lượt đón, Năm → Tháng, có T1. | Tại JFK, cộng các tháng về năm khớp 3/3 năm. |
| [D1.2](../../dashboard/dashboard.Report/definition/pages/d1b00000000000000006/visuals/276b247e87cc97c9fb7e/visual.json) | Cột nhóm theo giờ, hai chuỗi đón và trả từ A3. | Đúng cấu hình. Cần dùng ngày của từng vai trò khi đối chiếu. |
| [D1.3](../../dashboard/dashboard.Report/definition/pages/d1b00000000000000006/visuals/9027a586fd19c19e4c25/visual.json) | Thanh ngang theo [DestinationAxis](../../dashboard/dashboard.SemanticModel/definition/tables/DestinationAxis.tmdl), có tốc độ và USD/chuyến trong tooltip và định dạng động [Destination Volume]. | Mặc định Top 8 cả ở slicer, bookmark đặt lại và DAX. Tại JFK trả đúng 8 điểm đến. D1 giữ cả tuyến ngoài phạm vi P3.4. |
| [D1.4](../../dashboard/dashboard.Report/definition/pages/d1b00000000000000006/visuals/86d2cc96590cff22cdc8/visual.json) | Donut cơ cấu thanh toán từ A7 theo khu vực. Tắt số ở tâm để tránh cắt nhãn, tỷ trọng đặt bên ngoài. | Khớp số chuyến thanh toán của 5 khu vực có dữ liệu. |

**[T1 · Tooltip Tháng](../../dashboard/dashboard.Report/definition/pages/t1b00000000000000007/page.json).** Trang ẩn 240 × 184, gồm tiêu đề, 6 thẻ số, 6 nhãn và nền. Diện tích giảm 42,5% so với 320 × 240. Có 6 liên kết Canvas, nhiều hơn 4 vị trí trong đặc tả. Kết quả kiểm tra số và màu trình bày ở mục 5.

<a id="loc"></a>

## 4. Bộ lọc, điều hướng và OLAP

### 4.1. Bộ lọc theo phạm vi

| Nhóm | Trang áp dụng | Hành vi được kiểm tra |
| --- | --- | --- |
| `SG_Year` và `SG_Month` | P1–P4 | Dùng năm và số tháng 1–12. Đổi năm không giữ năm cũ trong giá trị tháng. Trục xu hướng vẫn dùng năm-tháng. |
| `SG_Borough` | P1–P3 | Mở rộng từ P2–P3 trong thiết kế. Cùng ngữ cảnh quận cho tổng quan, doanh thu và tuyến. |
| `SG_Date`, `SG_Vendor` | P2–P3 | Chung ngày cụ thể và hãng. Đóng bảng nâng cao giữ lựa chọn. Có nút xóa riêng ngày, hãng và cả kỳ. |
| Biểu phí | P4 | Lọc hồ sơ A5. Cơ cấu thanh toán và KPI thẻ A7 giữ mọi biểu phí. |
| Vai trò và Top N | P3, D1 | Vai trò đón/trả dùng cho bản đồ và bảng nhiệt P3. Top N tuyến P3 và Top N điểm đến D1 là hai lựa chọn cục bộ. |
| Pipeline, trạng thái, schema | P5 | Pipeline và trạng thái tác động số liệu lần chạy. Schema tác động tệp. Không đồng bộ thời gian chuyến xe vào ETL. |
| Ngữ cảnh khu vực | D1 | Nhận ZoneLabel và ngữ cảnh drill-through. Bộ lọc thêm ở D1 không nằm trong nhóm đồng bộ ngược. Dùng ← để về nguồn. |

**Các ngoại lệ có chủ đích.** P1.2 giữ ba đường năm. P2.1a bỏ lọc năm, tháng và ngày để so sánh 2022 với 2023. P2.1b cùng KPI tháng 5–6 bỏ lọc ngày và tháng, giữ năm. Hai waterfall vẫn nhận quận và hãng. Nếu đưa trực tiếp một tháng hoặc một ngày vào DAX của phép so sánh cần trọn kỳ thì kết quả có thể trống. Đây là lý do phải kiểm cả tương tác visual.

**Điều hướng.** Menu trên giữ bộ lọc chung. Nút ↺ và menu dưới áp bookmark giới hạn vào trang đích, gồm các slicer dùng chung trên trang đó. P5 không xóa lọc P1–P4. D1 đặt lại lọc thêm, giữ ngữ cảnh nguồn. Bản mới thay cơ chế reset toàn bộ của thiết kế. Kiểm tra cấu hình cho thấy 50 bookmark có đích hợp lệ, mở/đóng bảng và đổi waterfall không ghi đè dữ liệu. Mô phỏng các trạng thái thanh bên không phát hiện chồng khung giữa các điều khiển đang hiện.

### 4.2. Ca chuyển kỳ và lọc chung P2–P3

Phạm vi Manhattan, hãng CMT, trừ khi có chú thích. Các giá trị dưới đây được tính bằng cách truyền ngữ cảnh vào mô hình. Chuyển trang bằng chuột là bước khác.

| Tình huống | Chuyến | Thuần (USD) | Kết quả |
| --- | ---: | ---: | --- |
| Tháng 5/2022 | 947.875 | 17.188.197,34 | Khớp SQL |
| Tháng 5/2023 | 829.480 | 19.462.415,85 | Khớp SQL |
| Hai tháng 5 trên | 1.777.355 | 36.650.613,19 | Bằng tổng của hai năm |
| 01/05/2023 | 23.510 | 547.582,75 | Doanh thu ngày bằng tổng doanh thu các giờ |
| 01 và 02/05/2023 | 51.352 | 1.192.204,86 | 2 ngày đã chọn |
| Chọn 01/05 và 01/06, chỉ giữ tháng 5 | 23.510 | 547.582,75 | 1/2 ngày trong kỳ, màu hổ phách |
| Giữ ngày 01/05 rồi đổi tháng 6 | — | — | Lệch ngày, cảnh báo đỏ, bấm × |

Với riêng 17 giờ tháng 5/2023, số chuyến đổi từ 57.051 xuống 1.656 khi chọn ngày 01/05, thành 3.533 khi chọn thêm ngày 02/05, rồi trở lại 57.051 sau khi bỏ ngày. Bỏ cả kỳ không xóa hãng và quận theo danh sách đích bookmark.

### 4.3. Đối chiếu phân cấp và drill-through

| Luồng | Đối chiếu đã thực hiện | Kết quả |
| --- | --- | --- |
| P1.1 · Năm → Quý → Tháng → Ngày | Tổng chuyến so với cộng ngày trong từng quý và từng tháng | 12/12 quý, 36/36 tháng khớp |
| P2.2 và P2.3 · Quận → Khu vực | Doanh thu theo quận so với tổng ZoneLabel sau khi bỏ lọc is_nyc_zone | 7/7 nhóm khớp, gồm EWR và Unknown |
| P3.2 · Khung giờ → Giờ | Cộng 6 giờ của mỗi khung, kiểm tra 7 thứ × 24 giờ theo hai vai trò | 4/4 khung đón và 336/336 ô theo vai trò khớp |
| P3.4 · Top tuyến | So tên tuyến và số chuyến với SQL, 20 toàn kỳ, 10 Queens, 10 JFK, 10 tháng 5/2023 | 50/50 vị trí khớp |
| P4.1 · Tháng → Quận | Tổng thanh toán tháng so với cộng quận | 36/36 tháng khớp |
| P4.3 · Nhóm khách → Biểu phí → Cự ly | Cộng ngược qua hai cấp | 4/4 nhóm khớp |
| P5.3 · Năm → Tháng | Tỷ lệ năm so với tỷ lệ tháng có trọng số số chuyến | 3/3 năm khớp |
| P2.3, P3.1, P3.4 → D1 | Có ZoneLabel, định nghĩa drill-through và ca DAX theo vùng, ngày, hãng | 3/3 nguồn đã mở được D1 bằng chuột phải. P2.3 truyền vùng và năm, P3.1 truyền JFK Airport, P3.4 truyền đúng vùng đón. Xem mục 8.4. |
| D1.1 và D1.3 tại JFK | Cộng tháng về năm và đếm điểm đến được xếp hạng theo đúng trường hiển thị | 3/3 năm khớp. Top 5, 8, 10, 15, 20 trả đúng số dòng |

**Ca kiểm tra trường dữ liệu.** Truy vấn cũ dùng tên điểm đến thô trả 261 dòng tại JFK. D1.3 dùng nhãn phân biệt các vùng trùng tên. Top 5, 8, 10, 15 và 20 đều trả đúng số dòng khi dùng trục đang gắn vào biểu đồ.

**Lỗi phát hiện khi bấm thử P3.4 → D1.** Khi vào D1 từ tuyến Upper East Side South → Upper East Side North, bộ lọc tuyến truyền theo đã khiến Top 8 chỉ còn một dòng. D1.3 dùng trục điểm đến độc lập `DestinationAxis[dropoff_zone_display]`. Các số đo số chuyến, vận tốc và doanh thu mỗi chuyến bỏ lọc `dim_route`, sau đó áp từng điểm đến bằng `TREATAS`. Vùng đón, thời gian và hãng đi theo các chiều riêng.

| Phạm vi của Upper East Side South | Tính trực tiếp từ A6 | Mở theo vùng | Thêm lọc tuyến từ P3.4 |
| --- | ---: | ---: | ---: |
| Cả kỳ | 8 | 8 | 8 |
| Tháng 5/2023, hãng 1 | 8 | 8 | 8 |

Đã so cả tên và số chuyến của từng hạng với phép lấy 8 dòng đầu từ A6. Chi tiết mph và USD/chuyến khớp giữa hai cách vào D1. Tuyến đến Upper East Side North vẫn đứng đầu, từ 743.520 chuyến toàn kỳ còn 7.479 chuyến khi giới hạn tháng 5/2023 và hãng 1.

<a id="mau"></a>

## 5. Màu sắc, số âm dương và tooltip

Tám màu đầu của theme đăng ký trong báo cáo khớp tệp thiết kế. Màu nền chính `#FDFBF2`, thanh bên `#F8F4E6` rộng 224 px. Bảng dưới phân biệt giá trị màu DAX trả về với màu được khai báo tĩnh. Chưa đo màu từng điểm ảnh trên màn hình.

| Thành phần | Quy tắc và bằng chứng | Đánh giá |
| --- | --- | --- |
| P1.1 | Một cột đỉnh vàng `#F5C518` tại 10/2022, 35 cột xám `#C8C9CC` | Khớp |
| P1.2 | 2023 vàng, 2022 ô-liu `#6F7F3C`, 2021 xám | Khớp màu khai báo |
| P1.3 doanh thu | 22 tháng tăng xanh `#2B8A4B`, 13 giảm đỏ `#D04A3F`, 1 tháng thiếu kỳ màu xám | 36/36 đúng dấu hoặc trạng thái |
| P1.3 số chuyến | 18 tăng xanh, 17 giảm đỏ, 1 thiếu kỳ xám | 36/36 đúng dấu hoặc trạng thái |
| P2 KPI tháng 5–6 | 2021 xanh, 2022 và 2023 đỏ | Khớp biến động của cả 3 năm |
| P2 waterfall | MR02 và MR03 đều tăng xanh, giảm đỏ. Tổng dùng nâu đậm `#2B2416` | Đã đồng bộ màu tăng của MR03 với MR02 |
| P2.3, P3.1, P3.2 | Thang từ `#FAF8EE` qua `#FFF3B8`, `#FCE484`, `#F5C518` đến `#D99200` | Có thêm bậc vàng nhạt. Ma trận đón và trả đều dùng đủ 5 màu |
| P3.4 | Thanh vàng cho tuyến đầu, xám cho các tuyến còn lại. Chấm tròn ô-liu biểu diễn mph, hình thoi hổ phách biểu diễn USD/chuyến | Tỷ lệ 10 thanh theo số chuyến được đối chiếu với SQL |
| P4.1 và D1.4 | Thẻ tín dụng vàng, tiền mặt xám | Khớp cấu hình |
| P4.4 | Nassau or Westchester vàng ở tập 5 nhóm. Trong tập Standard, JFK, Newark, màu vàng chuyển sang Newark | Tô đỉnh theo tập chọn |
| P5.1 và P5.4 | Màu theo lượt chạy. Tách bước quality_audit_and_tests của mage_run_3 thành chuỗi xanh riêng. Thời lượng 16,23 phút ở lượt 2 và 3,02 phút ở lượt 3. Trạng thái SUCCESS có chữ xanh trên nền `#DFF4E4` | KPI toàn bộ thành công màu `#2B8A4B`, chưa đủ thành công `#D04A3F`, rỗng `#6E6555` |
| D1 · Dòng ròng | East Harlem South +629.237 xanh, JFK −3.680.726 đỏ | Khớp quy tắc trả trừ đón |
| T1 | MoM và YoY dương xanh, âm đỏ, thiếu kỳ nâu xám `#6E6555` | 72/72 trạng thái màu khớp giá trị. Có 1 MoM và 12 YoY thiếu kỳ |
| P2, P3 · Ngày | Lệch hoàn toàn `#B42318`, khớp một phần `#905500`, hợp lệ `#2B2416` | Ba nhánh DAX trả đúng mã màu |

### 5.1. Sáu điểm gắn T1

Các dòng dưới dùng **tháng 03/2022** trong mô hình, với các điều kiện ghi rõ ở cột thứ hai. Đây là phép thử có truyền ngữ cảnh, không phải sáu lần rê chuột mới.

| Vị trí | Ngữ cảnh | Chuyến | Thuần (USD) | MoM | YoY | USD/chuyến | DQ sạch |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| P1.1 | Mọi khu vực | 3.627.891 | 75.046.179,62 | 28,63% | 119,35% | 20,80 | 98,32% |
| P1.2 | Xác định cả tháng và năm | 3.627.891 | 75.046.179,62 | 28,63% | 119,35% | 20,80 | 98,32% |
| P1.3 | Mọi khu vực | 3.627.891 | 75.046.179,62 | 28,63% | 119,35% | 20,80 | 98,32% |
| P2.3 | Manhattan | 3.259.742 | 57.334.762,49 | 23,91% | 105,71% | 17,68 | 98,83% |
| P4.1 | Mọi phương thức | 3.627.891 | 75.046.179,62 | 28,63% | 119,35% | 20,80 | 98,32% |
| D1.1 | JFK Airport | 152.737 | 9.311.374,18 | 46,95% | 379,97% | 61,55 | 97,00% |

Trên P1.2, nếu ngữ cảnh chỉ có tháng 5 trên trục và chứa cả ba năm, tiêu đề là **T1 · Tháng 05 · 3 năm**, tổng là **9.609.031 chuyến**. Nếu bỏ cả bộ lọc cấp báo cáo 2021–2023 khi viết DAX độc lập, kết quả thành 9.609.032. Không dùng trường hợp sau để kết luận dashboard lệch một chuyến.

Tháng 01/2022, T1 trả **−30,22% MoM** màu đỏ và **+95,83% YoY** màu xanh. Với tháng 03/2021, YoY trả **Không đủ kỳ**. Tại một ngày lẻ, không dùng số liệu chưa trọn tháng để tính tăng trưởng tháng. Kết quả lịch sử lần 9 đã ghi nhận T1 trên 6 vị trí. Trên bản đã sửa, đã quan sát T1 ở P1.1 cho **08/2023** với **2.824.201** chuyến, **81,70 triệu USD**, MoM **−2,60%** đỏ, YoY **+19,50%** xanh, **29,26 USD/chuyến** và **96,94%** sạch. Chưa xác nhận lại bằng chuột cả sáu vị trí.

<a id="ton"></a>

## 6. Kết quả sau sửa và giới hạn còn lại

| Trạng thái | Hạng mục | Bằng chứng và giới hạn |
| --- | --- | --- |
| Đã sửa | KPI P5 và biểu đồ 5.1 | KEEPFILTERS giữ điều kiện trạng thái. COALESCE trả 0 khi rỗng. Đã kiểm tra trùng tên tham chiếu trong truy vấn của từng visual sau lỗi run_id trên Desktop. |
| Đã sửa | Chi tiết P2 và phạm vi P3 | Đã đưa 46.684.300,92 USD của Unknown vào P2.2, P2.3. KPI và bản đồ P3 ghi rõ phạm vi khu vực. Nhịp độ và theo giờ có thể gồm Unknown. |
| Đã bổ sung cảnh báo | Ngày ngoài kỳ | Bộ lọc chung giữ lựa chọn ngày khi đổi tháng. Nếu giao rỗng, cảnh báo đỏ kèm hướng dẫn bấm ×. MR02 và MR03 vẫn giữ đủ kỳ so sánh. |
| Đã sửa | Trục, mốc và xếp hạng | P1 có đường bình quân, nét đứt 2021 và thanh doanh thu. P3.4 có thanh ngang. P4.2 dùng hai mốc động. P5.1 có bốn cấp. D1 mặc định Top 8. |
| Đã sửa | P3.4 → D1.3 chỉ còn một điểm đến | Tách trục điểm đến để Top 8 xét tất cả tuyến xuất phát từ vùng đã chọn. Đối chiếu cả tập toàn kỳ và tập thu hẹp theo tháng, hãng tại mục 4.3. |
| Đã làm rõ | Ngữ cảnh T1 | P1.2 phân biệt tháng của nhiều năm. Phụ đề P4.1 nêu tổng tháng mọi phương thức và phạm vi biểu phí. Sáu liên kết vẫn trỏ tới T1. |
| Khác biệt hiển thị | Map, bảng và thẻ | Map chuẩn còn cảnh báo vòng đời. P2.3 dùng màu chữ, P5.4 dùng màu nền ô và KPI dùng Card cổ điển. Nhãn phụ P4.4 và D1.3 đã hiển thị. Một số bảng vẫn cần cuộn để xem hết cột. |

**Những thay đổi đã có chủ đích** gồm cột chồng 100% tại P4.1 để T1 nhận đúng tháng, bộ lọc ngày trong bảng nâng cao, tách năm và số tháng, đặt lại theo trang và dùng ZoneLabel phân biệt khu vực trùng tên. Không xếp những thay đổi này cùng nhóm lỗi phép tính.

**Đặc tả đã cập nhật.** Các giá trị gốc và số đã đối chiếu ở mục 3.1 cho phép kiểm tra lại phạm vi DQ, LaGuardia, giờ cao điểm, tuyến hạng 7–8, tỷ trọng thẻ, nguồn P5 và số liệu JFK.

<a id="phuluc"></a>

## 7. Phụ lục đối soát chi tiết

Mỗi dòng khớp trình bày một lần giá trị chung của hai phía. Dấu **—** biểu thị không áp dụng, không có kỳ so sánh hoặc không đo tại phạm vi đó. Giá trị bình quân và tỷ lệ trong phụ lục được rút gọn để đọc. Các kiểm tra dùng độ chính xác trước khi rút gọn.

<details>
<summary>A. 36 tháng · Chuyến, khách, tiền và chất lượng</summary>

| Tháng | Chuyến | Khách | Tiền gộp | Thuần | Đủ điều kiện tiền | USD/chuyến | Cước/dặm | DQ lỗi | DQ sạch |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2021-01 | 1.369.753 | 1.794.601 | 23.935.647,47 | 24.018.554,98 | 1.362.528 | 17,63 | 4,1122 | 2,3458% | 97,6542% |
| 2021-02 | 1.371.689 | 1.795.692 | 24.152.314,21 | 24.237.939,50 | 1.364.465 | 17,76 | 4,2846 | 2,3111% | 97,6889% |
| 2021-03 | 1.925.130 | 2.518.464 | 34.497.309,13 | 34.212.997,39 | 1.915.383 | 17,86 | 4,2268 | 2,0547% | 97,9453% |
| 2021-04 | 2.171.215 | 2.874.016 | 40.297.848,08 | 40.037.808,94 | 2.160.780 | 18,53 | 4,2042 | 2,0192% | 97,9808% |
| 2021-05 | 2.507.075 | 3.383.036 | 47.355.596,12 | 47.507.337,46 | 2.495.401 | 19,04 | 4,1504 | 1,8424% | 98,1576% |
| 2021-06 | 2.834.204 | 3.895.597 | 55.019.040,68 | 55.206.844,52 | 2.820.889 | 19,57 | 4,1889 | 1,6972% | 98,3028% |
| 2021-07 | 2.822.113 | 3.931.702 | 56.096.815,48 | 56.295.339,19 | 2.808.219 | 20,05 | 4,0436 | 1,8224% | 98,1776% |
| 2021-08 | 2.788.300 | 3.818.658 | 56.321.096,11 | 56.525.361,77 | 2.774.784 | 20,37 | 3,9863 | 1,8527% | 98,1473% |
| 2021-09 | 2.963.778 | 4.016.526 | 61.853.091,01 | 61.235.548,68 | 2.950.793 | 20,75 | 4,1575 | 2,3464% | 97,6536% |
| 2021-10 | 3.463.485 | 4.732.936 | 70.230.398,72 | 70.458.149,53 | 3.448.695 | 20,43 | 4,2400 | 1,6532% | 98,3468% |
| 2021-11 | 3.472.897 | 4.754.680 | 71.800.311,70 | 72.051.369,93 | 3.457.008 | 20,84 | 4,2114 | 1,4533% | 98,5467% |
| 2021-12 | 3.214.319 | 4.487.577 | 67.134.920,40 | 67.407.322,90 | 3.197.409 | 21,08 | 4,1493 | 1,6428% | 98,3572% |
| 2022-01 | 2.463.936 | 3.324.169 | 47.232.281,88 | 47.036.378,69 | 2.450.524 | 19,19 | 4,0445 | 1,7198% | 98,2802% |
| 2022-02 | 2.979.429 | 4.006.137 | 58.092.048,97 | 58.342.493,74 | 2.963.237 | 19,69 | 4,1931 | 1,6096% | 98,3904% |
| 2022-03 | 3.627.891 | 4.875.588 | 74.711.893,56 | 75.046.179,62 | 3.607.152 | 20,80 | 4,1137 | 1,6794% | 98,3206% |
| 2022-04 | 3.599.902 | 4.921.688 | 76.281.854,50 | 76.619.628,32 | 3.579.976 | 21,40 | 4,1056 | 1,6592% | 98,3408% |
| 2022-05 | 3.588.292 | 4.821.239 | 79.223.951,81 | 79.590.345,11 | 3.567.047 | 22,31 | 4,1035 | 1,8336% | 98,1664% |
| 2022-06 | 3.557.692 | 4.792.144 | 78.688.869,20 | 78.297.340,41 | 3.534.337 | 22,15 | 4,1249 | 2,0490% | 97,9510% |
| 2022-07 | 3.174.363 | 4.386.947 | 68.043.359,12 | 68.433.507,87 | 3.152.399 | 21,71 | 4,0095 | 2,0710% | 97,9290% |
| 2022-08 | 3.152.694 | 4.353.905 | 67.952.761,95 | 68.366.736,73 | 3.129.630 | 21,84 | 3,9947 | 2,2103% | 97,7897% |
| 2022-09 | 3.183.784 | 4.252.079 | 72.136.987,13 | 72.340.174,09 | 3.161.723 | 22,88 | 4,1451 | 2,2225% | 97,7775% |
| 2022-10 | 3.675.384 | 4.905.091 | 81.768.749,46 | 82.257.761,20 | 3.648.520 | 22,55 | 4,1634 | 2,3411% | 97,6589% |
| 2022-11 | 3.252.670 | 4.360.904 | 71.786.387,36 | 72.239.103,55 | 3.227.366 | 22,38 | 4,1874 | 2,5540% | 97,4460% |
| 2022-12 | 3.399.585 | 4.646.436 | 83.466.471,48 | 84.053.885,90 | 3.371.590 | 24,93 | 4,7095 | 2,5539% | 97,4461% |
| 2023-01 | 3.066.731 | 4.080.782 | 82.863.705,31 | 83.468.576,09 | 3.040.949 | 27,45 | 5,4269 | 2,2273% | 97,7727% |
| 2023-02 | 2.914.003 | 3.838.267 | 78.381.600,43 | 78.974.728,41 | 2.888.523 | 27,34 | 5,4959 | 2,1834% | 97,8166% |
| 2023-03 | 3.403.660 | 4.481.350 | 94.634.027,66 | 95.362.788,28 | 3.373.222 | 28,27 | 5,5241 | 2,2130% | 97,7870% |
| 2023-04 | 3.288.249 | 4.421.675 | 92.956.913,80 | 93.708.663,09 | 3.257.599 | 28,77 | 5,5044 | 2,0513% | 97,9487% |
| 2023-05 | 3.513.664 | 4.636.051 | 101.766.021,28 | 102.566.426,05 | 3.480.878 | 29,47 | 5,6072 | 2,1577% | 97,8423% |
| 2023-06 | 3.307.259 | 4.390.931 | 96.137.360,23 | 96.562.924,78 | 3.275.226 | 29,48 | 5,5492 | 2,3019% | 97,6981% |
| 2023-07 | 2.907.093 | 3.956.344 | 83.050.030,30 | 83.876.281,66 | 2.875.360 | 29,17 | 5,4600 | 2,6938% | 97,3062% |
| 2023-08 | 2.824.201 | 3.795.212 | 80.851.309,60 | 81.698.803,04 | 2.792.322 | 29,26 | 5,4261 | 3,0567% | 96,9433% |
| 2023-09 | 2.846.741 | 3.671.128 | 84.781.396,93 | 85.213.535,23 | 2.816.596 | 30,25 | 5,7684 | 4,4165% | 95,5835% |
| 2023-10 | 3.522.269 | 4.578.657 | 102.749.077,92 | 103.726.816,29 | 3.484.480 | 29,77 | 5,7586 | 4,4188% | 95,5812% |
| 2023-11 | 3.339.731 | 4.355.225 | 95.836.227,29 | 96.783.227,66 | 3.302.207 | 29,31 | 5,8384 | 4,1025% | 95,8975% |
| 2023-12 | 3.376.527 | 4.501.213 | 96.371.223,25 | 97.410.383,94 | 3.333.289 | 29,22 | 5,9416 | 3,3352% | 96,6648% |

</details>

<details>
<summary>B. 36 tháng · Biến động số chuyến và doanh thu</summary>

| Tháng | Chuyến MoM | Chuyến YoY | Thuần MoM | Thuần YoY |
| --- | ---: | ---: | ---: | ---: |
| 2021-01 | — | — | — | — |
| 2021-02 | 0,14% | — | 0,91% | — |
| 2021-03 | 40,35% | — | 41,15% | — |
| 2021-04 | 12,78% | — | 17,03% | — |
| 2021-05 | 15,47% | — | 18,66% | — |
| 2021-06 | 13,05% | — | 16,21% | — |
| 2021-07 | −0,43% | — | 1,97% | — |
| 2021-08 | −1,20% | — | 0,41% | — |
| 2021-09 | 6,29% | — | 8,33% | — |
| 2021-10 | 16,86% | — | 15,06% | — |
| 2021-11 | 0,27% | — | 2,26% | — |
| 2021-12 | −7,45% | — | −6,45% | — |
| 2022-01 | −23,35% | 79,88% | −30,22% | 95,83% |
| 2022-02 | 20,92% | 117,21% | 24,04% | 140,71% |
| 2022-03 | 21,76% | 88,45% | 28,63% | 119,35% |
| 2022-04 | −0,77% | 65,80% | 2,10% | 91,37% |
| 2022-05 | −0,32% | 43,13% | 3,88% | 67,53% |
| 2022-06 | −0,85% | 25,53% | −1,62% | 41,83% |
| 2022-07 | −10,77% | 12,48% | −12,60% | 21,56% |
| 2022-08 | −0,68% | 13,07% | −0,10% | 20,95% |
| 2022-09 | 0,99% | 7,42% | 5,81% | 18,13% |
| 2022-10 | 15,44% | 6,12% | 13,71% | 16,75% |
| 2022-11 | −11,50% | −6,34% | −12,18% | 0,26% |
| 2022-12 | 4,52% | 5,76% | 16,36% | 24,70% |
| 2023-01 | −9,79% | 24,46% | −0,70% | 77,46% |
| 2023-02 | −4,98% | −2,20% | −5,38% | 35,36% |
| 2023-03 | 16,80% | −6,18% | 20,75% | 27,07% |
| 2023-04 | −3,39% | −8,66% | −1,73% | 22,30% |
| 2023-05 | 6,86% | −2,08% | 9,45% | 28,87% |
| 2023-06 | −5,87% | −7,04% | −5,85% | 23,33% |
| 2023-07 | −12,10% | −8,42% | −13,14% | 22,57% |
| 2023-08 | −2,85% | −10,42% | −2,60% | 19,50% |
| 2023-09 | 0,80% | −10,59% | 4,30% | 17,80% |
| 2023-10 | 23,73% | −4,17% | 21,73% | 26,10% |
| 2023-11 | −5,18% | 2,68% | −6,69% | 33,98% |
| 2023-12 | 1,10% | −0,68% | 0,65% | 15,89% |

</details>

<details>
<summary>C. 36 tháng · Đối chiếu A2, A3, A4, A5, A6 và A7</summary>

Mỗi tháng, số chuyến ở A2, A3 đón, nhịp độ đón, A5, A6, A7 đều khớp số chuyến A1 của bảng A. Thuần A2 và A6 đều bằng thuần A1. Hai cột số trùng dưới đây lần lượt đếm số bảng có cùng giá trị. DAX nhịp độ dùng A3 và được so với SQL A4.

| Tháng | Chuyến trùng A1 | Thuần trùng A1 | A3 trả | Tip A5 | mph A5 | Dặm TB A5 | Khách TB A5 | Thẻ A7 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2021-01 | 6/6 | 2/2 | 1.369.633 | 23,76% | 12,4897 | 2,9330 | 1,4418 | 68,22% |
| 2021-02 | 6/6 | 2/2 | 1.371.591 | 23,79% | 11,3384 | 2,8386 | 1,4399 | 69,25% |
| 2021-03 | 6/6 | 2/2 | 1.925.076 | 23,87% | 11,6556 | 2,8791 | 1,4333 | 69,92% |
| 2021-04 | 6/6 | 2/2 | 2.170.653 | 23,48% | 11,6008 | 2,9923 | 1,4363 | 71,48% |
| 2021-05 | 6/6 | 2/2 | 2.507.419 | 23,44% | 11,7010 | 3,1020 | 1,4517 | 72,92% |
| 2021-06 | 6/6 | 2/2 | 2.833.939 | 23,52% | 11,2510 | 3,1633 | 1,4734 | 73,32% |
| 2021-07 | 6/6 | 2/2 | 2.821.702 | 23,44% | 12,1027 | 3,3708 | 1,4981 | 71,89% |
| 2021-08 | 6/6 | 2/2 | 2.788.808 | 23,35% | 12,5535 | 3,4879 | 1,4801 | 71,90% |
| 2021-09 | 6/6 | 2/2 | 2.963.276 | 23,28% | 11,6175 | 3,4095 | 1,4618 | 73,50% |
| 2021-10 | 6/6 | 2/2 | 3.463.835 | 23,52% | 11,1830 | 3,2625 | 1,4605 | 75,32% |
| 2021-11 | 6/6 | 2/2 | 3.472.798 | 23,63% | 11,2143 | 3,3499 | 1,4567 | 75,13% |
| 2021-12 | 6/6 | 2/2 | 3.214.735 | 23,79% | 11,7465 | 3,4388 | 1,4760 | 73,48% |
| 2022-01 | 6/6 | 2/2 | 2.463.905 | 23,66% | 13,2742 | 3,1534 | 1,4204 | 76,09% |
| 2022-02 | 6/6 | 2/2 | 2.979.422 | 23,64% | 11,9535 | 3,1290 | 1,4229 | 77,07% |
| 2022-03 | 6/6 | 2/2 | 3.627.175 | 23,59% | 12,3904 | 3,3815 | 1,4191 | 76,77% |
| 2022-04 | 6/6 | 2/2 | 3.599.362 | 23,45% | 12,1097 | 3,5137 | 1,4439 | 75,91% |
| 2022-05 | 6/6 | 2/2 | 3.589.270 | 23,21% | 12,0856 | 3,6902 | 1,4242 | 75,81% |
| 2022-06 | 6/6 | 2/2 | 3.557.430 | 23,18% | 11,9941 | 3,6374 | 1,4277 | 75,77% |
| 2022-07 | 6/6 | 2/2 | 3.174.918 | 22,98% | 12,9953 | 3,6659 | 1,4595 | 74,55% |
| 2022-08 | 6/6 | 2/2 | 3.152.345 | 22,93% | 13,0012 | 3,7018 | 1,4518 | 74,65% |
| 2022-09 | 6/6 | 2/2 | 3.183.126 | 22,92% | 11,9563 | 3,7505 | 1,4132 | 75,91% |
| 2022-10 | 6/6 | 2/2 | 3.676.157 | 23,15% | 12,1227 | 3,6669 | 1,4127 | 76,37% |
| 2022-11 | 6/6 | 2/2 | 3.252.574 | 23,29% | 11,8744 | 3,6139 | 1,4143 | 76,35% |
| 2022-12 | 6/6 | 2/2 | 3.399.978 | 22,89% | 11,7575 | 3,6155 | 1,4462 | 75,12% |
| 2023-01 | 6/6 | 2/2 | 3.066.715 | 22,35% | 13,0429 | 3,4177 | 1,3862 | 78,63% |
| 2023-02 | 6/6 | 2/2 | 2.913.959 | 22,42% | 12,5139 | 3,3533 | 1,3758 | 79,26% |
| 2023-03 | 6/6 | 2/2 | 3.402.522 | 22,38% | 12,2626 | 3,4638 | 1,3756 | 79,03% |
| 2023-04 | 6/6 | 2/2 | 3.289.255 | 22,27% | 12,3403 | 3,5600 | 1,4079 | 78,09% |
| 2023-05 | 6/6 | 2/2 | 3.513.464 | 22,15% | 11,8520 | 3,5880 | 1,3830 | 78,50% |
| 2023-06 | 6/6 | 2/2 | 3.306.978 | 22,08% | 12,2215 | 3,6262 | 1,3926 | 78,38% |
| 2023-07 | 6/6 | 2/2 | 2.907.717 | 21,83% | 12,8068 | 3,6670 | 1,4240 | 76,63% |
| 2023-08 | 6/6 | 2/2 | 2.823.680 | 21,82% | 12,8990 | 3,6979 | 1,4085 | 76,18% |
| 2023-09 | 6/6 | 2/2 | 2.846.056 | 21,91% | 11,4657 | 3,6143 | 1,3763 | 77,05% |
| 2023-10 | 6/6 | 2/2 | 3.523.192 | 22,20% | 11,5144 | 3,5372 | 1,3788 | 78,09% |
| 2023-11 | 6/6 | 2/2 | 3.339.099 | 22,34% | 11,2221 | 3,4203 | 1,3758 | 78,75% |
| 2023-12 | 6/6 | 2/2 | 3.377.566 | 22,41% | 11,0390 | 3,3653 | 1,4271 | 76,25% |

</details>

<details>
<summary>D. 36 tệp Parquet · Dòng nguồn, tiền gộp, SHA-256 và quarantine</summary>

Đơn vị ở đây là tệp nguồn. Đọc số hàng từ metadata Parquet, cộng total_amount trên từng lô và đối chiếu mã tệp với meta.file_manifest. Mỗi tệp có trạng thái PUBLISHED. Số dòng tệp khớp số dòng Fact theo manifest cộng quarantine. Không thay tháng tệp cho tháng đón trong bảng A.

| Tên tệp | Dòng Parquet | Dòng Fact | Quarantine | Gộp (USD) | SHA-256 |
| --- | ---: | ---: | ---: | ---: | --- |
| yellow_tripdata_2021-01.parquet | 1.369.769 | 1.369.769 | 0 | 23.935.896,09 | Khớp |
| yellow_tripdata_2021-02.parquet | 1.371.709 | 1.371.709 | 0 | 24.152.554,68 | Khớp |
| yellow_tripdata_2021-03.parquet | 1.925.152 | 1.925.152 | 0 | 34.497.561,26 | Khớp |
| yellow_tripdata_2021-04.parquet | 2.171.187 | 2.171.187 | 0 | 40.297.643,90 | Khớp |
| yellow_tripdata_2021-05.parquet | 2.507.109 | 2.507.109 | 0 | 47.355.964,95 | Khớp |
| yellow_tripdata_2021-06.parquet | 2.834.264 | 2.834.264 | 0 | 55.020.387,73 | Khớp |
| yellow_tripdata_2021-07.parquet | 2.821.746 | 2.821.746 | 0 | 56.088.554,11 | Khớp |
| yellow_tripdata_2021-08.parquet | 2.788.757 | 2.788.757 | 0 | 56.330.383,81 | Khớp |
| yellow_tripdata_2021-09.parquet | 2.963.793 | 2.963.793 | 0 | 61.853.398,78 | Khớp |
| yellow_tripdata_2021-10.parquet | 3.463.504 | 3.463.504 | 0 | 70.230.890,51 | Khớp |
| yellow_tripdata_2021-11.parquet | 3.472.949 | 3.472.949 | 0 | 71.801.509,86 | Khớp |
| yellow_tripdata_2021-12.parquet | 3.214.369 | 3.214.369 | 0 | 67.135.925,24 | Khớp |
| yellow_tripdata_2022-01.parquet | 2.463.931 | 2.463.931 | 0 | 47.232.005,23 | Khớp |
| yellow_tripdata_2022-02.parquet | 2.979.431 | 2.979.431 | 0 | 58.092.213,64 | Khớp |
| yellow_tripdata_2022-03.parquet | 3.627.882 | 3.627.882 | 0 | 74.711.296,00 | Khớp |
| yellow_tripdata_2022-04.parquet | 3.599.920 | 3.599.920 | 0 | 76.282.899,60 | Khớp |
| yellow_tripdata_2022-05.parquet | 3.588.295 | 3.588.295 | 0 | 79.223.815,69 | Khớp |
| yellow_tripdata_2022-06.parquet | 3.558.124 | 3.558.124 | 0 | 78.700.064,09 | Khớp |
| yellow_tripdata_2022-07.parquet | 3.174.394 | 3.174.394 | 0 | 68.044.219,13 | Khớp |
| yellow_tripdata_2022-08.parquet | 3.152.677 | 3.152.677 | 0 | 67.952.543,91 | Khớp |
| yellow_tripdata_2022-09.parquet | 3.183.767 | 3.183.767 | 0 | 72.137.018,78 | Khớp |
| yellow_tripdata_2022-10.parquet | 3.675.411 | 3.675.411 | 0 | 81.768.856,53 | Khớp |
| yellow_tripdata_2022-11.parquet | 3.252.717 | 3.252.717 | 0 | 71.787.266,39 | Khớp |
| yellow_tripdata_2022-12.parquet | 3.399.549 | 3.399.549 | 0 | 83.465.746,20 | Khớp |
| yellow_tripdata_2023-01.parquet | 3.066.766 | 3.066.766 | 0 | 82.865.192,22 | Khớp |
| yellow_tripdata_2023-02.parquet | 2.913.955 | 2.913.955 | 0 | 78.380.973,40 | Khớp |
| yellow_tripdata_2023-03.parquet | 3.403.766 | 3.403.766 | 0 | 94.636.357,06 | Khớp |
| yellow_tripdata_2023-04.parquet | 3.288.250 | 3.288.250 | 0 | 92.957.238,38 | Khớp |
| yellow_tripdata_2023-05.parquet | 3.513.649 | 3.513.649 | 0 | 101.765.751,96 | Khớp |
| yellow_tripdata_2023-06.parquet | 3.307.234 | 3.307.234 | 0 | 96.137.076,72 | Khớp |
| yellow_tripdata_2023-07.parquet | 2.907.108 | 2.907.108 | 0 | 83.049.817,59 | Khớp |
| yellow_tripdata_2023-08.parquet | 2.824.209 | 2.824.209 | 0 | 80.851.980,99 | Khớp |
| yellow_tripdata_2023-09.parquet | 2.846.722 | 2.846.722 | 0 | 84.780.896,25 | Khớp |
| yellow_tripdata_2023-10.parquet | 3.522.285 | 3.522.285 | 0 | 102.749.881,66 | Khớp |
| yellow_tripdata_2023-11.parquet | 3.339.715 | 3.339.715 | 0 | 95.835.681,81 | Khớp |
| yellow_tripdata_2023-12.parquet | 3.376.567 | 3.376.567 | 0 | 96.372.563,85 | Khớp |

</details>

<details>
<summary>E. P3 · 10 tuyến, tốc độ, thuần/chuyến và 50 vị trí xếp hạng</summary>

| Hạng | Tuyến | Chuyến | mph | USD/chuyến |
| ---: | --- | ---: | ---: | ---: |
| 1 | Upper East Side South → Upper East Side North | 743.520 | 7,9398 | 13,2576 |
| 2 | Upper East Side North → Upper East Side South | 635.533 | 6,9137 | 13,8174 |
| 3 | Upper East Side South → Upper East Side South | 506.421 | 6,0408 | 12,1965 |
| 4 | Upper East Side North → Upper East Side North | 488.484 | 6,7321 | 11,7045 |
| 5 | Upper East Side South → Midtown Center | 315.176 | 6,3533 | 14,4406 |
| 6 | Midtown Center → Upper East Side South | 303.035 | 6,6961 | 14,5175 |
| 7 | Lincoln Square East → Upper West Side South | 277.804 | 8,4099 | 12,7991 |
| 8 | Upper West Side South → Lincoln Square East | 276.899 | 7,4936 | 12,3661 |
| 9 | Upper West Side South → Upper West Side North | 272.909 | 8,1890 | 11,8551 |
| 10 | Midtown Center → Upper East Side North | 266.727 | 8,3285 | 18,5111 |

| Phạm vi | Hạng | Tuyến | Chuyến |
| --- | ---: | --- | ---: |
| JFK | 1 | JFK Airport → JFK Airport | 233.768 |
| JFK | 2 | JFK Airport → Times Sq/Theatre District | 202.473 |
| JFK | 3 | JFK Airport → Clinton East | 136.063 |
| JFK | 4 | JFK Airport → Midtown South | 111.384 |
| JFK | 5 | JFK Airport → Murray Hill | 95.579 |
| JFK | 6 | JFK Airport → Midtown Center | 90.702 |
| JFK | 7 | JFK Airport → Midtown North | 88.635 |
| JFK | 8 | JFK Airport → East Chelsea | 82.471 |
| JFK | 9 | JFK Airport → Midtown East | 79.210 |
| JFK | 10 | JFK Airport → Baisley Park | 70.849 |
| 05/2023 | 1 | Upper East Side South → Upper East Side North | 25.702 |
| 05/2023 | 2 | Upper East Side North → Upper East Side South | 21.920 |
| 05/2023 | 3 | Upper East Side South → Upper East Side South | 17.480 |
| 05/2023 | 4 | Upper East Side North → Upper East Side North | 16.330 |
| 05/2023 | 5 | Midtown Center → Upper East Side South | 11.958 |
| 05/2023 | 6 | Upper East Side South → Midtown Center | 11.688 |
| 05/2023 | 7 | Midtown Center → Upper East Side North | 10.167 |
| 05/2023 | 8 | Lincoln Square East → Upper West Side South | 9.155 |
| 05/2023 | 9 | Upper West Side South → Lincoln Square East | 8.917 |
| 05/2023 | 10 | Upper East Side South → Midtown East | 8.724 |
| Queens | 1 | JFK Airport → JFK Airport | 233.768 |
| Queens | 2 | JFK Airport → Times Sq/Theatre District | 202.473 |
| Queens | 3 | LaGuardia Airport → Times Sq/Theatre District | 168.082 |
| Queens | 4 | JFK Airport → Clinton East | 136.063 |
| Queens | 5 | JFK Airport → Midtown South | 111.384 |
| Queens | 6 | LaGuardia Airport → Midtown Center | 101.109 |
| Queens | 7 | JFK Airport → Murray Hill | 95.579 |
| Queens | 8 | JFK Airport → Midtown Center | 90.702 |
| Queens | 9 | JFK Airport → Midtown North | 88.635 |
| Queens | 10 | JFK Airport → East Chelsea | 82.471 |
| Toàn kỳ | 1 | Upper East Side South → Upper East Side North | 743.520 |
| Toàn kỳ | 2 | Upper East Side North → Upper East Side South | 635.533 |
| Toàn kỳ | 3 | Upper East Side South → Upper East Side South | 506.421 |
| Toàn kỳ | 4 | Upper East Side North → Upper East Side North | 488.484 |
| Toàn kỳ | 5 | Upper East Side South → Midtown Center | 315.176 |
| Toàn kỳ | 6 | Midtown Center → Upper East Side South | 303.035 |
| Toàn kỳ | 7 | Lincoln Square East → Upper West Side South | 277.804 |
| Toàn kỳ | 8 | Upper West Side South → Lincoln Square East | 276.899 |
| Toàn kỳ | 9 | Upper West Side South → Upper West Side North | 272.909 |
| Toàn kỳ | 10 | Midtown Center → Upper East Side North | 266.727 |
| Toàn kỳ | 11 | Lenox Hill West → Upper East Side North | 261.906 |
| Toàn kỳ | 12 | Upper East Side South → Midtown East | 255.458 |
| Toàn kỳ | 13 | Upper East Side North → Midtown Center | 242.775 |
| Toàn kỳ | 14 | JFK Airport → JFK Airport | 233.768 |
| Toàn kỳ | 15 | Upper West Side North → Upper West Side South | 232.268 |
| Toàn kỳ | 16 | Yorkville West → Lenox Hill West | 226.680 |
| Toàn kỳ | 17 | Upper East Side North → Lenox Hill West | 224.961 |
| Toàn kỳ | 18 | Lincoln Square East → Upper West Side North | 223.979 |
| Toàn kỳ | 19 | Upper East Side North → Upper West Side South | 219.156 |
| Toàn kỳ | 20 | Upper East Side South → Lenox Hill West | 218.957 |

</details>

<details>
<summary>F. P3 · 336 ô nhịp độ theo thứ, giờ và vai trò</summary>

**Đón khách**

| Giờ | Thứ 2 | Thứ 3 | Thứ 4 | Thứ 5 | Thứ 6 | Thứ 7 | Chủ nhật |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 00h | 225.137 | 209.830 | 271.707 | 333.470 | 461.191 | 690.908 | 688.058 |
| 01h | 116.821 | 96.881 | 126.988 | 167.054 | 269.169 | 549.746 | 570.553 |
| 02h | 64.558 | 50.468 | 65.085 | 90.462 | 156.847 | 412.377 | 414.782 |
| 03h | 43.711 | 30.907 | 39.861 | 54.658 | 90.831 | 273.677 | 289.178 |
| 04h | 51.201 | 38.493 | 43.975 | 52.937 | 73.886 | 146.870 | 163.469 |
| 05h | 98.386 | 94.590 | 97.181 | 100.759 | 106.083 | 78.993 | 83.427 |
| 06h | 261.342 | 280.317 | 284.864 | 287.369 | 259.606 | 135.896 | 122.913 |
| 07h | 489.486 | 565.786 | 576.961 | 570.051 | 482.613 | 208.425 | 181.617 |
| 08h | 653.375 | 764.531 | 778.278 | 762.177 | 644.504 | 328.417 | 271.388 |
| 09h | 688.850 | 798.418 | 812.364 | 801.431 | 710.268 | 507.522 | 426.022 |
| 10h | 718.532 | 811.708 | 832.790 | 830.059 | 772.507 | 669.184 | 597.783 |
| 11h | 755.690 | 847.299 | 878.706 | 879.371 | 827.477 | 795.752 | 713.715 |
| 12h | 818.969 | 902.449 | 939.097 | 947.960 | 881.557 | 894.578 | 806.747 |
| 13h | 845.641 | 923.367 | 958.683 | 963.074 | 910.564 | 928.880 | 826.540 |
| 14h | 919.664 | 1.012.242 | 1.033.290 | 1.042.801 | 1.016.246 | 940.933 | 854.155 |
| 15h | 959.516 | 1.038.412 | 1.057.478 | 1.071.198 | 1.041.304 | 967.433 | 844.504 |
| 16h | 935.781 | 1.022.343 | 1.041.151 | 1.048.197 | 1.017.302 | 979.415 | 844.036 |
| 17h | 1.008.233 | 1.124.675 | 1.156.940 | 1.153.786 | 1.121.515 | 1.014.882 | 842.004 |
| 18h | 1.024.423 | 1.190.118 | 1.223.769 | 1.228.385 | 1.193.305 | 1.035.452 | 815.926 |
| 19h | 865.522 | 1.016.120 | 1.086.429 | 1.088.617 | 1.118.241 | 994.555 | 711.863 |
| 20h | 738.627 | 888.101 | 941.412 | 956.544 | 902.575 | 839.496 | 636.006 |
| 21h | 684.146 | 864.963 | 919.151 | 937.982 | 862.215 | 815.407 | 585.106 |
| 22h | 561.887 | 739.856 | 814.931 | 865.872 | 889.445 | 848.826 | 492.825 |
| 23h | 377.880 | 508.576 | 581.805 | 687.480 | 830.204 | 810.572 | 367.022 |

**Trả khách**

| Giờ | Thứ 2 | Thứ 3 | Thứ 4 | Thứ 5 | Thứ 6 | Thứ 7 | Chủ nhật |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 00h | 265.523 | 250.822 | 325.491 | 391.691 | 524.801 | 740.989 | 736.333 |
| 01h | 139.077 | 117.658 | 151.254 | 196.168 | 307.889 | 589.342 | 607.905 |
| 02h | 75.153 | 58.696 | 75.045 | 102.972 | 176.955 | 444.551 | 445.100 |
| 03h | 45.276 | 32.756 | 41.870 | 57.905 | 98.475 | 297.573 | 312.622 |
| 04h | 47.741 | 34.409 | 40.627 | 50.461 | 73.055 | 171.127 | 188.850 |
| 05h | 80.965 | 76.126 | 78.830 | 82.785 | 90.754 | 79.666 | 86.583 |
| 06h | 213.581 | 229.143 | 234.083 | 235.794 | 215.844 | 120.629 | 110.582 |
| 07h | 426.870 | 487.953 | 496.827 | 493.180 | 420.220 | 194.612 | 171.188 |
| 08h | 615.455 | 711.722 | 726.541 | 712.623 | 613.198 | 301.979 | 252.300 |
| 09h | 691.142 | 796.438 | 809.674 | 795.495 | 694.561 | 466.723 | 391.586 |
| 10h | 711.736 | 805.147 | 822.447 | 817.533 | 754.227 | 632.820 | 559.890 |
| 11h | 739.397 | 826.083 | 851.339 | 850.577 | 802.128 | 757.721 | 680.451 |
| 12h | 807.824 | 898.770 | 929.840 | 935.380 | 871.812 | 866.955 | 776.894 |
| 13h | 834.384 | 909.324 | 944.513 | 949.013 | 887.051 | 915.290 | 809.905 |
| 14h | 881.508 | 970.163 | 993.149 | 996.112 | 961.713 | 922.202 | 833.987 |
| 15h | 953.729 | 1.035.388 | 1.053.468 | 1.060.788 | 1.030.763 | 953.047 | 836.541 |
| 16h | 938.475 | 1.019.715 | 1.033.324 | 1.038.811 | 1.017.788 | 971.517 | 846.107 |
| 17h | 1.000.674 | 1.102.623 | 1.132.475 | 1.132.819 | 1.112.364 | 1.009.078 | 849.977 |
| 18h | 1.067.803 | 1.232.958 | 1.268.132 | 1.268.007 | 1.220.285 | 1.039.048 | 845.357 |
| 19h | 918.434 | 1.089.129 | 1.159.200 | 1.165.325 | 1.169.534 | 1.026.606 | 744.499 |
| 20h | 756.189 | 909.435 | 967.568 | 986.709 | 947.976 | 875.993 | 654.067 |
| 21h | 694.814 | 867.517 | 924.401 | 940.801 | 864.104 | 818.152 | 601.729 |
| 22h | 591.820 | 774.808 | 843.479 | 891.272 | 881.434 | 838.893 | 518.150 |
| 23h | 415.355 | 562.605 | 642.494 | 735.665 | 855.408 | 836.249 | 399.356 |

Ô đón cao nhất là thứ 5 lúc 18h với 1.228.385 lượt. Ô trả cao nhất là thứ 4 lúc 18h với 1.268.132 lượt. Đây là tổng của các ngày cùng thứ và giờ trong 36 tháng.

</details>

<details>
<summary>G. P4 · Biểu phí và phương thức thanh toán</summary>

| Mã | Biểu phí | Chuyến | mph | Tip | USD/chuyến | Hiện trên 4.2 và 4.4 |
| ---: | --- | ---: | ---: | ---: | ---: | --- |
| 0 | Unknown / Unmapped Rate | 4.515.166 | 13,9484 | 0,0135% | 30,6792 | Không |
| 1 | Standard rate | 99.557.172 | 10,5927 | 23,8394% | 20,7136 | Có |
| 2 | JFK | 3.671.188 | 21,2588 | 20,5701% | 79,5191 | Có |
| 3 | Newark | 288.881 | 23,9161 | 19,9665% | 103,6261 | Có |
| 4 | Nassau or Westchester | 163.242 | 29,3020 | 15,4443% | 108,5644 | Có |
| 5 | Negotiated fare | 673.440 | 22,8104 | 14,4131% | 78,3469 | Có |
| 6 | Group ride | 619 | 42,6771 | 255,6908% | 29,1541 | Không |

| Mã | Phương thức | Chuyến | Tỷ trọng |
| ---: | --- | ---: | ---: |
| 0 | Unknown / Missing Payment | 4.156.354 | 3,81773% |
| 1 | Credit card | 82.422.760 | 75,70771% |
| 2 | Cash | 20.837.809 | 19,14013% |
| 3 | No charge | 589.330 | 0,54132% |
| 4 | Dispute | 863.443 | 0,79310% |
| 5 | Unknown | 12 | 0,00001% |

Không cộng nhóm Unknown mã 5 vào nhóm thiếu dữ liệu mã 0 khi đối chiếu từng loại. Group ride có 619 chuyến và bị loại khỏi hai biểu đồ xếp hạng. Điều kiện này không tự áp cho KPI và treemap.

</details>

<details>
<summary>H. D1 · Mẫu khu vực và P3 · Hãng, quận</summary>

| Khóa | Khu vực | Chuyến A1 | Đón A3 | Trả A3 | Ròng | Thuần (USD) | USD/chuyến | A7 |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 56 | Corona | 7.690 | 7.690 | 33.442 | 25.752 | 334.646,81 | 44,0325 | 7.690 |
| 57 | Corona | 617 | 617 | 3.006 | 2.389 | 24.145,90 | 39,5834 | 617 |
| 75 | East Harlem South | 809.451 | 809.451 | 1.438.688 | 629.237 | 14.693.731,32 | 18,2890 | 809.451 |
| 105 | Governor's Island/Ellis Island/Liberty Island | 39 | 39 | 50 | 11 | 1.126,91 | 28,8951 | 39 |
| 132 | JFK Airport | 4.932.654 | 4.932.654 | 1.251.928 | −3.680.726 | 333.527.411,25 | 68,5992 | 4.932.654 |

Bộ SQL còn xét khóa 103 và 104 nhưng không có số chuyến để đưa vào nhóm 40 ô. Với vùng không có chuyến, DAX tỷ lệ sạch trả trống. Đối chiếu theo nhãn duy nhất tránh cộng Corona #56 và #57 thành 8.307 chuyến khi drill-through.

| Phạm vi | Chuyến A2 | Đón A3 | Nhịp độ đón | Tuyến A6 |
| --- | ---: | ---: | ---: | ---: |
| Hãng chưa xác định | 192.329 | 192.329 | 192.329 | 192.329 |
| CMT | 30.641.424 | 30.641.424 | 30.641.424 | 30.641.424 |
| VeriFone | 78.035.955 | 78.035.955 | 78.035.955 | 78.035.955 |
| Unknown | 1.321.781 | 1.321.781 | 1.321.781 | 1.321.781 |
| EWR | 18.245 | 18.245 | 18.245 | 18.245 |
| Queens | 9.320.124 | 9.320.124 | 9.320.124 | 9.320.124 |
| Bronx | 249.207 | 249.207 | 249.207 | 249.207 |
| Manhattan | 97.014.486 | 97.014.486 | 97.014.486 | 97.014.486 |
| Staten Island | 9.496 | 9.496 | 9.496 | 9.496 |
| Brooklyn | 936.369 | 936.369 | 936.369 | 936.369 |

</details>

<details>
<summary>I. P5 · Thời lượng các lần chạy</summary>

| Run | Trạng thái | Tổng thời lượng bước (phút) | Thời gian thực tế theo nhãn DAX |
| --- | --- | ---: | --- |
| mage_run_3 | SUCCESS | 41,3167 | 42p 17s |
| mage_run_2 | SUCCESS | 49,5833 | 50p 40s |
| mage_run_1 | SUCCESS | 613,3000 | 6g 12p |

Cộng thời gian từng bước có thể khác thời gian bắt đầu đến kết thúc một lần chạy. KPI nạp gia tăng gần nhất dùng 42,2967 phút của lần chạy thành công gần nhất. Tổng thời lượng các bước tương ứng là 41,3167 phút.

</details>

<a id="laplai"></a>

## 8. Cách tái kiểm

Các truy vấn ví dụ dưới đây giữ nguyên phạm vi đối chiếu. Chạy ở chế độ chỉ đọc và so sánh với mô hình đã nhập cùng đợt dữ liệu. Không cộng trực tiếp các tỷ lệ. Khi roll-up phải tính lại từ tổng tử số và tổng mẫu số.

### 8.1. Phân tách Fact theo năm đón khách

```sql
BEGIN READ ONLY;
SET LOCAL statement_timeout='9min';
SET LOCAL max_parallel_workers_per_gather=1;
SET LOCAL work_mem='4MB';
SELECT (CASE WHEN "PickupDateKey" BETWEEN 20210101 AND 20231231 THEN "PickupDateKey"/10000 ELSE 0 END) AS yr,
count(*) AS trips, sum("PassengerCount") AS pax, sum("TotalAmount") AS gross, sum("TotalAmount") FILTER (WHERE "IsAmountUsable") AS net, count(*) FILTER (WHERE "IsAmountUsable") AS valid_amount, count(*) FILTER (WHERE NOT ("IsTimeUsable" AND "IsDistanceUsable" AND "IsAmountUsable")) AS dq_issue,
count(*) FILTER (WHERE "PickupZoneKey"=132) AS jfk_pu, count(*) FILTER (WHERE "PaymentTypeKey"=1) AS cards
FROM dds."FactTaxiTrip" GROUP BY 1 ORDER BY 1;
COMMIT;
```

### 8.2. Đối chiếu 36 tháng

DAX lấy đủ 27 chỉ tiêu theo khóa tháng. Thước đo nhịp độ dùng vai trò đón mặc định. SQL kiểm tra độc lập phía kho ở ngay dưới.

```dax
EVALUATE SUMMARIZECOLUMNS(dim_month[month_key],TREATAS({2021,2022,2023},dim_month[year_number]),
    "trips",[Trips],
    "pax",[Passengers],
    "gross",[Revenue Gross],
    "net",[Revenue Net],
    "valid_amount",[Trips Amount OK],
    "avg_rev",[Avg Revenue per Trip],
    "fare_mile",[Fare per Mile],
    "dq_issue_pct",[DQ Issue Rate %],
    "quality",[DQ Clean Rate %],
    "trips_mom",[Trips MoM %],
    "trips_yoy",[Trips YoY %],
    "net_mom",[Revenue Net MoM %],
    "net_yoy",[Revenue Net YoY %],
    "a2",[Trips Hourly],
    "net2",[Revenue Net Hourly],
    "a3",[Pickups],
    "a3_drop",[Dropoffs],
    "a4",[Rhythm Trips],
    "a5",[Trips Profile],
    "tip_rate",[Tip Rate Profile %],
    "mph",[Avg Speed Profile mph],
    "avg_dist",[Avg Distance Profile],
    "avg_pax",[Avg Passengers Profile],
    "a6",[Route Trips],
    "net6",[Route Revenue Net],
    "a7",[Payment Trips],
    "card_share",[Credit Card Share %]) ORDER BY dim_month[month_key]
```

<details>
<summary>SQL đối chiếu tháng từ 7 bảng Mart</summary>

```sql
WITH a1 AS (
 SELECT pickup_date_key/100 AS k,
 sum(trip_count) AS trips, sum(passenger_sum) AS pax, sum(revenue_gross) AS gross,
 sum(revenue_net) AS net, sum(trip_count_amount_ok) AS valid_amount, sum(trip_count_dq_issue) AS dq_issue,
 sum(trip_count_passenger_null) AS missing_pax,
 sum(trip_count) FILTER (WHERE pickup_zone_key = 132) AS jfk_pu,
 sum(revenue_net)/NULLIF(sum(trip_count_amount_ok),0) AS avg_rev,
 sum(fare_sum_amt_dist_ok)/NULLIF(sum(distance_sum_amt_dist_ok),0) AS fare_mile,
 sum(trip_count_dq_issue)/NULLIF(sum(trip_count),0) AS dq_issue_pct,
 1 - sum(trip_count_dq_issue)/NULLIF(sum(trip_count),0) AS quality,
 sum(fare_net) AS fare, sum(tip_net) AS tip, sum(extra_net) AS extra, sum(tolls_net+airport_net) AS tolls_airport,
 sum(mta_tax_net+improvement_net) AS mta_improvement, sum(congestion_net) AS congestion
 FROM mart.agg_trip_daily WHERE pickup_date_key BETWEEN 20210101 AND 20231231 GROUP BY 1
), a2 AS (
 SELECT month_key AS k, sum(trip_count) AS a2, sum(revenue_net) AS net2
 FROM mart.agg_trip_hourly GROUP BY 1
), a3 AS (
 SELECT month_key AS k, sum(trip_count) FILTER (WHERE role='PICKUP') AS a3,
 sum(trip_count) FILTER (WHERE role='DROPOFF') AS a3_drop FROM mart.agg_zone_activity GROUP BY 1
), a4 AS (
 SELECT date_key/100 AS k, sum(trip_count) AS a4 FROM mart.agg_rhythm WHERE role='PICKUP' GROUP BY 1
), a5 AS (
 SELECT month_key AS k, sum(trip_count) AS a5, sum(tip_sum_tip_base)/NULLIF(sum(fare_sum_tip_base),0) AS tip_rate,
 3600*sum(distance_sum_td_ok)/NULLIF(sum(duration_sum_td_ok),0) AS mph,
 sum(distance_sum_dist_ok)/NULLIF(sum(trip_count_dist_ok),0) AS avg_dist, sum(passenger_sum_valid)/NULLIF(sum(trip_count_passenger_valid),0) AS avg_pax
 FROM mart.agg_trip_profile GROUP BY 1
), a6 AS (
 SELECT month_key AS k, sum(trip_count) AS a6, sum(revenue_net) AS net6
 FROM mart.agg_route_monthly GROUP BY 1
), a7 AS (
 SELECT month_key AS k, sum(trip_count) AS a7, sum(trip_count) FILTER (WHERE payment_type_key=1) AS cards,
 sum(trip_count) FILTER (WHERE payment_type_key=1)/NULLIF(sum(trip_count),0) AS card_share
 FROM mart.agg_payment_monthly GROUP BY 1
)
SELECT *, trips/lag(trips) OVER (ORDER BY k) - 1 AS trips_mom, trips/lag(trips,12) OVER (ORDER BY k)-1 AS trips_yoy,
net/lag(net) OVER (ORDER BY k)-1 AS net_mom, net/lag(net,12) OVER (ORDER BY k)-1 AS net_yoy
FROM a1 JOIN a2 USING (k) JOIN a3 USING (k) JOIN a4 USING (k) JOIN a5 USING (k) JOIN a6 USING (k) JOIN a7 USING (k)
ORDER BY k;
```

</details>

<details>
<summary>SQL các nhóm tuyến, biểu phí, khu vực và vận hành</summary>

**Tuyến nội vùng**

```sql
SELECT route_label, sum(trip_count) AS trips, 3600*sum(distance_sum_td_ok)/NULLIF(sum(duration_sum_td_ok),0) AS speed,
sum(revenue_net)/NULLIF(sum(trip_count_amount_ok),0) AS avg_rev
FROM mart.agg_route_monthly a JOIN mart.dim_route r USING (route_key)
WHERE a.month_key BETWEEN 202101 AND 202312 AND r.is_nyc_route GROUP BY 1 ORDER BY 2 DESC LIMIT 10;
```

**Biểu phí**

```sql
SELECT rate_code_key, "RateCodeName",sum(trip_count) AS trips, 3600*sum(distance_sum_td_ok)/NULLIF(sum(duration_sum_td_ok),0) AS speed,
sum(tip_sum_tip_base)/NULLIF(sum(fare_sum_tip_base),0) AS tip, sum(revenue_net)/NULLIF(sum(trip_count_amount_ok),0) AS avg_rev
FROM mart.agg_trip_profile p JOIN dds."DimRateCode" r ON p.rate_code_key=r."RateCodeKey"
WHERE month_key BETWEEN 202101 AND 202312 GROUP BY 1,2 ORDER BY 1;
```

**Khu vực mẫu**

```sql
SELECT "ZoneKey","ZoneName",d.trips,a.pu,a.do,a.do-a.pu AS flow,d.net,d.avg_rev,p.a7 FROM mart.dim_zone z
LEFT JOIN (SELECT zone_key, sum(trip_count) FILTER (WHERE role='PICKUP') AS pu, sum(trip_count) FILTER (WHERE role='DROPOFF') AS do
FROM mart.agg_zone_activity WHERE month_key BETWEEN 202101 AND 202312 GROUP BY 1) a ON a.zone_key=z."ZoneKey"
LEFT JOIN (SELECT pickup_zone_key, sum(trip_count) AS trips, sum(revenue_net) AS net, sum(revenue_net)/NULLIF(sum(trip_count_amount_ok),0) AS avg_rev
FROM mart.agg_trip_daily WHERE pickup_date_key BETWEEN 20210101 AND 20231231 GROUP BY 1) d ON z."ZoneKey"=d.pickup_zone_key
LEFT JOIN (SELECT pickup_zone_key, sum(trip_count) AS a7 FROM mart.agg_payment_monthly WHERE month_key BETWEEN 202101 AND 202312 GROUP BY 1) p ON z."ZoneKey"=p.pickup_zone_key
WHERE "ZoneKey" IN (56,57,75,103,104,105,132) ORDER BY 1;
```

**Các KPI vận hành**

```sql
SELECT COUNT(*) AS runs, COUNT(*) FILTER (WHERE run_status='SUCCESS') AS success,
(SELECT COUNT(*) FROM meta.file_manifest WHERE load_status='PUBLISHED') AS files,
(SELECT sum(fact_rows) FROM meta.file_manifest) AS facts, (SELECT sum(quarantine_rows) FROM meta.file_manifest) AS quarantine,
(SELECT total_duration_seconds/60 FROM meta.v_pipeline_run_summary WHERE pipeline_name='master_etl_pipeline' AND run_status='SUCCESS' ORDER BY finished_at DESC LIMIT 1) AS duration,
(SELECT count(*) FROM meta.dq_rule_config WHERE is_active) AS rules FROM meta.v_pipeline_run_summary;
```

</details>

### 8.3. Tái hiện trường hợp trạng thái không có dữ liệu ở P5

```dax
EVALUATE
CALCULATETABLE (
    ROW (
        "ThanhCong", [ETL Success Runs],
        "SoLanChay", [ETL Total Runs],
        "Nhan", [ETL Pass Label]
    ),
    TREATAS ( { "FAILED" }, v_pipeline_run_summary[run_status] )
)
```

Trước khi sửa, điều kiện SUCCESS đã thay thế bộ lọc trên cùng cột. Ca FAILED cho ra `3`, `BLANK()`, `3 /  PASS`. Sau sửa, tử số dùng `KEEPFILTERS` và mẫu số trả 0 nếu không có bản ghi.

| Ngữ cảnh thử sau sửa | Thành công | Tổng | Nhãn | Màu |
| --- | ---: | ---: | --- | --- |
| Không giới hạn trạng thái | 3 | 3 | 3 / 3 PASS | Xanh |
| SUCCESS | 3 | 3 | 3 / 3 PASS | Xanh |
| FAILED | 0 | 0 | Không có lượt chạy | Nâu xám |
| RUNNING | 0 | 0 | Không có lượt chạy | Nâu xám |
| Giá trị không tồn tại | 0 | 0 | Không có lượt chạy | Nâu xám |

Dữ liệu hiện có ba lần SUCCESS. Các trường hợp rỗng được tạo bằng bộ lọc DAX. Chưa có lần chạy thất bại thật để kiểm chứng nhãn khi tổng lớn hơn 0 và số thành công nhỏ hơn tổng. Schema không có dữ liệu trả **Không có tệp**.

### 8.4. Các bước xác nhận giao diện trước nghiệm thu

Đã kiểm tra các trang trong Power BI Desktop ở chế độ vừa trang (58% trên máy thử), riêng T1 ở 100%. Sau khi xuất từ PBIP, đã đóng phiên thử và mở lại trực tiếp `dashboard/dashboard.pbix`. Tệp vào P1 với các bộ lọc mặc định. Các ô trống trong lúc nạp đã hiện đủ số liệu sau khi tải xong. P5 không còn lỗi truy vấn trùng tên.

Trong một lần chạy đồng thời dashboard và hai bản sao, máy đã báo `OutOfMemoryException`. Sau khi giải phóng dung lượng và chạy từng bản kiểm thử, lỗi không xuất hiện lại. Các kết quả dưới đây lấy từ các phiên tải thành công.

- [x] P1 tải đủ KPI, đường bình quân, nét đứt 2021, hai nhãn tỷ lệ bên ngoài donut và thanh vàng trong bảng.
- [x] P2 hiển thị Unknown trong cả 2.2 và 2.3. MR03 có màu tăng xanh.
- [x] P3 tải nền bản đồ, ma trận, biểu đồ giờ và 10 tuyến. Chỉ tuyến 743.520 chuyến được tô vàng ở trạng thái mặc định.
- [x] P4 có cột chồng 100% và hai đường tham chiếu trên biểu đồ phân tán.
- [x] P5 tải năm KPI và biểu đồ thời lượng. Chọn từng dòng nhật ký đều được 1 / 1 PASS và đúng các bước của lượt đó. Thẻ nạp tăng lần lượt là —, 50,7 và 42,3 phút. Bỏ chọn trả về 3 / 3 PASS.
- [x] D1 mở trực tiếp có 8 điểm đến. Đã thu gọn từ tháng lên ba năm và mở lại cấp tháng trên D1.1. T1 hiển thị tiêu đề và sáu giá trị hoặc thông báo thiếu kỳ.
- [x] P3.1 → D1 trên PBIX chính. Bấm chuột phải lên bong bóng JFK Airport. D1 nhận Queens và JFK Airport, hiển thị 4,93 triệu lượt đón, 1,25 triệu lượt trả, dòng ròng −3,68 triệu màu đỏ, doanh thu thuần 333,53 triệu USD và Top 8 điểm đến.
- [x] Thanh P4.4 ghi vận tốc và USD/chuyến. D1.3 ghi số chuyến, mph và USD/chuyến. D1.4 hiển thị tỷ trọng ngoài vòng. Bước kiểm tra chất lượng của lượt 3 trên P5.1 có thanh xanh 3,02 phút.
- [x] P3.4 → D1 bằng menu chuột phải tại điểm đón Upper East Side South. D1 trả đúng khu vực và có đủ 8 điểm đến.
- [x] P2.3 → D1 trên PBIX chính. Mở Manhattan rồi chọn ô Upper East Side South của năm 2023. D1 giữ đúng vùng, chỉ hiển thị 12 tháng năm 2023, doanh thu thuần 36,88 triệu USD và 8 điểm đến. Đã hoàn tác thao tác mở nhóm và quay lại P1.

Các thao tác sau chưa được kiểm lại đầy đủ trên bản cuối.

- [ ] Xem toàn bộ các trang chính ở mức 100% và kiểm tra cuộn ngang, cuộn dọc.
- [ ] Chọn tháng 5 ở P1 rồi đổi năm 2022 sang 2023. Kiểm tra cột xu hướng, ba đường so sánh và phạm vi T1.
- [ ] Tại P2 chọn Manhattan, CMT, ngày 01/05/2023. Dùng menu giữ lọc sang P3. Xác nhận 23.510 chuyến cả ngày và 1.656 chuyến lúc 17h ở biểu đồ tương ứng.
- [ ] Kiểm tra đổi MR02/MR03, đóng bảng nâng cao và xóa từng điều kiện. Khi ngày nằm ngoài kỳ, quan sát cảnh báo rồi bấm ×.
- [ ] Trên P3 chuyển vai trò đón/trả, kiểm tra điểm trên bản đồ và thử từng mức Top N qua slicer.
- [ ] Kết hợp bộ lọc ngày và hãng khi vào D1. Đổi Top N tại D1 rồi bấm ← để kiểm tra bộ lọc ở trang gốc.
- [ ] Tại P4 thay biểu phí và drill từ tháng xuống quận. Kiểm tra tỷ trọng thanh toán không bị lọc bởi biểu phí.
- [ ] Kiểm tra nút đặt lại P5 rồi quay về P2 bằng menu giữ lọc. Thử mở phân cấp 5.1 tới File ID khi tệp có dữ liệu.
- [ ] Rê chuột ở cả 6 vị trí T1, xem đủ tiêu đề, 6 số, màu MoM/YoY, đơn vị tiền và trường hợp thiếu kỳ.

Các ô trên là danh sách xác nhận thủ công cho phiên bản này. Không đánh dấu hoàn tất chỉ dựa vào kết quả DAX hoặc việc đọc được tệp cấu hình.

### 8.5. Tái kiểm Top 8 khi đi từ P3.4 sang D1

Trong Desktop, bấm chuột phải lên **Điểm đón** ở dòng đầu tiên của P3.4, chọn **Truy xuất nguồn gốc → Chi tiết Khu vực**. Đối chiếu với truy vấn dưới đây trong chế độ xem DAX. Giữ slicer Top N ở 8 hoặc để công thức dùng giá trị mặc định.

```dax
EVALUATE
FILTER (
    SUMMARIZECOLUMNS (
        DestinationAxis[dropoff_zone_display],
        TREATAS ( { 2021, 2022, 2023 }, dim_month[year_number] ),
        TREATAS ( { "Upper East Side South" }, dim_zone[ZoneLabel] ),
        TREATAS ( { "Upper East Side South → Upper East Side North" }, dim_route[route_display] ),
        TREATAS ( { TRUE () }, dim_route[is_nyc_route] ),
        "trips", [Destination Volume],
        "show", [Is In Top N Destinations],
        "detail", [Destination Detail]
    ),
    [show] = 1
)
ORDER BY [trips] DESC
```

Bỏ hai dòng TREATAS trên `dim_route` để so với trường hợp chỉ giữ vùng đón. Hai danh sách cần trùng cả tám dòng, dẫn đầu là Upper East Side North với 743.520 chuyến và Upper East Side South với 506.421 chuyến.
