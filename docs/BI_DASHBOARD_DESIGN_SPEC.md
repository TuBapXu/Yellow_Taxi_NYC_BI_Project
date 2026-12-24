# Bản Thiết Kế Nâng Cấp Hệ Thống Dashboard Power BI — NYC Yellow Taxi (v2.1)

> **Phiên bản 2.1 · Bộ lọc và chi tiết chuyến theo tháng.** Kho `DW_DB` chứa 108.870.632 dòng Fact từ 36 tệp. Kỳ phân tích 2021–2023 có 108.869.708 chuyến theo ngày đón.
> **Phạm vi** gồm các câu hỏi cơ bản và mở rộng của `CSC12107 — cq_BI_PROJECT_LAB_2627.pdf`, cùng trang giám sát ETL (P5). [Báo cáo đối soát chính thức](./verification_reports/Doi_Soat_Dashboard_Chinh_Thuc.md) ghi kết quả kiểm thử phiên bản 2.1 và giữ lại số liệu đối chứng của phiên bản 2.0.
> **Tài liệu tham chiếu** gồm [bảng màu](./powerbi_theme_nyc_yellow_taxi.json) và [sáu ảnh thiết kế ban đầu](./dashboard_mockups/). Các ảnh minh họa giữ bố cục gốc. Mục 4 ghi phương án triển khai trong [dự án Power BI](../dashboard/dashboard.pbip).

---

## 1. Tóm Tắt Nâng Cấp So Với Bản v1.0 & Ma Trận Phủ Đề Bài

Bản v2.0 kế thừa cách phân công câu hỏi và cách tính chỉ số từ các tổng ở tầng `mart` của v1.0. Bảng dưới tóm tắt mục tiêu thiết kế ban đầu.

| Khía cạnh | Bản v1.0 (Trước nâng cấp) | Bản v2.0 (Nâng cấp BA/DA chuyên sâu) | Giá trị mang lại |
| :--- | :--- | :--- | :--- |
| **Bảng màu & Nhận diện** | Xanh dương công sở (`#257DE0`) + 8 màu cầu vồng | **Kem ấm `#FDFBF2` + Vàng NYC Taxi `#F5C518` + Xám trung tính `#C8C9CC`** + Ô-liu `#6F7F3C` & Hổ phách `#E59A4B` | Đúng nhận diện NYC Yellow Taxi; áp dụng *Pre-attentive Highlight* (chỉ tô Vàng Top 1/đỉnh để mắt tập trung tức thì) |
| **Điều hướng trang** | Tab ngang trên đầu trang | Thanh bên rộng 224 px gồm P1–P5, bộ lọc chung và mốc cập nhật kho. | Các bộ lọc riêng nằm ở góc trên phải. Hai trang D1, D2 mở từ điểm dữ liệu. |
| **Chống trùng biểu đồ** | Lặp 3× Line, 3× Matrix, 3× Table, 2× 100% Stacked Column | **20+ hình thức trực quan khác biệt hoàn toàn giữa 6 trang** (Waterfall Bridge, NYC PostGIS Map, Combo Bar+Dot, Quadrant Scatter, Treemap 3 cấp, Diverging MoM, Stacked Area Stream...) | Mỗi trang có 1 "dấu ấn thị giác" riêng, không trùng lặp nội dung hay kiểu biểu đồ |
| **Giải mã MR02 & MR03** | Cột chồng 7–8 màu khó đọc chênh lệch tuyệt đối | **Waterfall Bridge** kèm bookmark đổi sang tháng 5 và 6, đóng khung T5–T6 trên ma trận nhiệt | Cước cơ bản chiếm **4,90 USD/chuyến (69,1%)** trong mức tăng bình quân 7,09 USD/chuyến |
| **Tuyến lộ trình CB07** | Bảng văn bản thuần | **Combo Horizontal Bar + Dual-Dot Overlay** (cột = Số chuyến, chấm Ô-liu = Vận tốc, thoi Hổ phách = `$/Chuyến`) + Top-N động | Thể hiện đồng thời 3 chiều định lượng trên cùng 1 visual (lấy cảm hứng từ mẫu thiết kế nhóm chọn) |
| **Đồng bộ bảng `A7`** | Visual 4.1 & D1.4 vẫn trỏ về `A1` | Đồng bộ chính xác sang **`mart.agg_payment_monthly` (`A7`)** | Khả thi 100% với tầng `mart` thực tế đang chạy trong `DW_DB` |
| **Giám sát ETL / DataOps** | Chưa có | **Bổ sung Trang P5 — Giám sát Pipeline & Chất lượng Kho** dùng 5 bảng/view `meta` và A1 cho tỷ lệ chuyến có cờ DQ | Khép kín câu chuyện từ nguồn Parquet → ETL Mage/dbt → Kho dữ liệu → Power BI |

### Ma trận phân công câu hỏi trong `cq_BI_PROJECT_LAB_2627.pdf`

| Trang | Ký hiệu | Đối tượng | Yêu cầu sở hữu | Phép toán OLAP tích hợp |
| :--- | :---: | :--- | :--- | :--- |
| **Tổng quan Điều hành & Tăng trưởng** | **P1** | Ban Giám đốc | `CB01`, `CB08`, `MR04` | Roll-up/Drill-down 4 cấp (`Năm → Quý → Tháng → Ngày`), Field Parameter, Tooltip `T1` |
| **Doanh thu & Cơ cấu Giá cước** | **P2** | Giám đốc Tài chính | `CB02` (Năm/Tháng/Ngày), `MR02`, `MR03`, `MR05B` | Drill-down (`Quận → Zone`, `Năm → Tháng`), Bookmark (`MR03 ↔ MR02`), **Drill-through → `D1`** |
| **Không gian, Nhịp độ & Tuyến Lộ trình** | **P3** | Quản lý Vận hành | `CB04`, `CB06`, `CB07`, `MR05 (5a)`, `MR05B_GIO`, `CB02` (Giờ) | Drill-down (`Khung giờ → Giờ`), Slicer `[Đón \| Trả]`, Dynamic Top-N, Field Parameter, **Drill-through → `D1`** |
| **Hành vi, Thanh toán & Biểu phí** | **P4** | Chuyên viên Phân tích | `CB03`, `CB05`, `MR01` | Roll-up/Drill-down (`Tháng → Quận`; `Nhóm khách → Biểu phí → Cự ly`), Cross-filter |
| **Giám sát Pipeline ETL & DataOps** | **P5** | Kỹ sư Dữ liệu / GV | **Nâng cao (DataOps)** — theo dõi lịch sử nạp, hiệu năng block, SHA-256 & DQ | Roll-up/Drill-down (`Pipeline → Lượt chạy → Block → Tệp`), Slicer Pipeline & Schema v1/v2 |
| **Hồ sơ Chi tiết Khu vực** *(ẩn trên menu)* | **D1** | Cả 3 nhóm | **OLAP Drill-through** (không tranh sở hữu yêu cầu) | Kế thừa toàn bộ bộ lọc từ `P2`/`P3` theo `dim_zone[ZoneLabel]` + nút `← Quay lại` |
| **Chi tiết chuyến** (ẩn trên menu) | **D2** | Phân tích và vận hành | Drill-through theo tháng đón | Dữ liệu từng chuyến từ PostgreSQL, có thể thu hẹp theo ngày, thanh toán và hãng. |
| **Tooltip Tháng** *(trang ẩn 240×184, ban đầu 320×240)* | **T1** | Dùng chung | Tooltip ngữ cảnh đa chỉ số khi rê chuột lên trục Tháng | Tự động hiển thị `Trips`, `Revenue Net`, `MoM %`, `YoY %`, `Avg $/Trip`, `DQ Clean %` |

---

## 2. Hệ Thống Nhận Diện, Bố Cục Sidebar & Quy Chuẩn Màu Sắc

### 2.1. Bảng màu chuẩn NYC Yellow Taxi (trích xuất từ bộ màu nhóm lựa chọn)

> Tập tin theme đã đóng gói sẵn tại [docs/powerbi_theme_nyc_yellow_taxi.json](./powerbi_theme_nyc_yellow_taxi.json) — trong Power BI Desktop chỉ cần vào **View → Themes → Browse for themes** để áp dụng đồng bộ cho cả 3 thành viên.

| Vai trò thiết kế | Mã HEX | Ứng dụng cụ thể trong Dashboard |
| :--- | :---: | :--- |
| **Nền Canvas (Warm Cream)** | `#FDFBF2` | Nền trang tạo cảm giác dịu mắt, cao cấp, làm nổi bật thẻ trắng |
| **Nền Sidebar trái (Warm Sand)** | `#F8F4E6` | Khung điều hướng cố định `224 px` bên trái, viền mảnh `#ECE5D0` |
| **Nền Card (Pure White)** | `#FFFFFF` | Thẻ KPI & khung biểu đồ bo góc `12–14 px`, bóng đổ nhẹ `6%` |
| **Vàng nhấn chủ đạo (NYC Taxi Yellow)** | `#F5C518` | **Chỉ dùng cho trọng tâm:** Top #1, tháng đỉnh, năm hiện tại (`2023`), chuỗi chính (`Credit Card`, `Pickup`, `Manhattan`), thanh viền thẻ active (`#FFF5C2` nền / `#EAD378` viền) |
| **Xám so sánh trung tính (Slate Gray)** | `#C8C9CC` | Các hạng #2–#10, năm nền (`2021`), `Cash`, `Dropoff` — giúp vàng nổi bật mà không rối mắt |
| **Chữ chính / Chữ phụ (Espresso)** | `#2B2416` / `#6E6555` | Tiêu đề, con số KPI đậm rõ nét; nhãn trục và phụ đề dịu mắt, độ tương phản đạt chuẩn WCAG AA |
| **Điểm nhấn chỉ số phụ (Olive & Amber)** | `#6F7F3C` · `#E59A4B` | Đường/chấm chỉ số thứ cấp (Vận tốc `mph`, Doanh thu/chuyến `$`, năm `2022`, biểu phí sân bay) |
| **Màu ngữ nghĩa (Tăng / Giảm)** | `#2B8A4B` · `#D04A3F` | Tăng trưởng dương/âm (`YoY`, `MoM`, `Net Flow`), trạng thái `SUCCESS`/`FAILED` trên P5 |
| **Thang nhiệt tuần tự (Heatmap)** | `#FAF8EE → #FCE484 → #F5C518 → #D99200` | Ma trận Doanh thu (P2), Heatmap 7×24h (P3), mật độ bản đồ PostGIS |

### 2.2. Bố cục 1600 × 900 và phạm vi bộ lọc

Thanh bên rộng 224 px. Dưới danh sách P1–P5 là các bộ lọc có tác dụng liên trang. Phía trên bên phải là bộ lọc riêng. D1 và D2 giữ ngữ cảnh drill-through, các lựa chọn bổ sung ở đây không ghi ngược về trang gốc.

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

---

## 3. Kiến trúc mô hình ngữ nghĩa Power BI trên `DW_DB`

Mô hình kết hợp **Import** và **DirectQuery**. Các bảng tổng hợp A1–A7, các chiều và dữ liệu giám sát ETL được nhập vào mô hình. Riêng [TripDetail](../dashboard/dashboard.SemanticModel/definition/tables/TripDetail.tmdl) truy vấn trực tiếp từ PostgreSQL. Chiều tháng lọc bảng chuyến qua `dim_date[DateKey]` → `TripDetail[PickupDateKey]`. Khóa ngày đón quyết định kỳ phân tích, kể cả khi ngày đón lệch tháng của tệp nguồn.

```mermaid
flowchart LR
    subgraph DIMS["Chiều dùng chung (1-nhiều · Lọc 1 chiều)"]
      DM["mart.dim_month<br/>(122 dòng · Slicer Năm/Tháng)"]
      DD["mart.dim_date<br/>(3.654 dòng)"]
      DH["mart.dim_hour<br/>(25 dòng · 0..23)"]
      DZ["mart.dim_zone<br/>(266 dòng · lat/lon/km²)"]
      DR["mart.dim_route<br/>(54.901 tuyến)"]
      DS["5 Dim dds<br/>Vendor · Payment · Rate<br/>Passenger · Distance"]
    end

    subgraph AGGS["7 bảng tổng hợp mart"]
      A1["A1 agg_trip_daily<br/>Ngày đón · Khu vực · Hãng"]
      A2["A2 agg_trip_hourly<br/>Ngày đón · Giờ · Khu vực · Hãng"]
      A3["A3 agg_zone_activity<br/>Vai trò · Ngày · Giờ · Khu vực · Hãng"]
      A4["A4 agg_rhythm<br/>Vai trò · Ngày · Giờ"]
      A5["A5 agg_trip_profile<br/>Tháng · Biểu phí · Nhóm khách · Cự ly · Thanh toán"]
      A6["A6 agg_route_monthly<br/>Ngày đón · Tuyến · Hãng"]
      A7["A7 agg_payment_monthly<br/>Ngày đón · Khu vực · Hãng · Thanh toán"]
    end

    subgraph OPS["Tầng DataOps meta dành cho P5"]
      M1["meta.v_pipeline_run_summary"]
      M2["meta.pipeline_step_run"]
      M3["meta.file_manifest"]
      M4["meta.etl_watermark · dq_rule_config"]
    end

    DM --> DD
    DD --> A1 & A2 & A3 & A4 & A6 & A7
    DM --> A5
    DH --> A2 & A3 & A4
    DZ --> A1 & A2 & A3 & A6 & A7
    DR --> A6
    DS --> A1 & A2 & A3 & A5 & A6 & A7
    M1 & M3 --> M2
    TD["TripDetail · DirectQuery · dds.FactTaxiTrip"]
    DD --> TD
    DZ --> TD
    DS --> TD
```

**Lưu ý tránh lỗi vòng lặp mô hình (Circular Dependency) khi nối quan hệ trong Power BI:**
1. `dim_month[month_key]` lọc `dim_date` theo tháng. `dim_date` lọc A1–A4, A6 và A7 theo khóa ngày. Riêng A5 nhận bộ lọc trực tiếp từ `dim_month`. Tên bảng A6 và A7 vẫn có hậu tố `monthly` sau khi thêm khóa ngày và hãng.
2. `dim_zone[ZoneKey]` nối **active** tới `agg_route_monthly[pickup_zone_key]`; **không** nối `dim_route` ngược lại `dim_zone`.
3. Tạo 3 bảng tham số ngắt kết nối (Disconnected Tables): `role_selector` (`PICKUP` / `DROPOFF`), `TopN_Parameter` (`5, 8, 10, 15, 20`) và `fare_driver_bridge` (7 dòng thành phần cước cho Waterfall `MR03`/`MR02`).
4. Bộ lọc cấp báo cáo `dim_month[year_number] IN {2021, 2022, 2023}` giới hạn các bảng chuyến xe theo thời gian tương ứng. Có 924 dòng Fact ngoài kỳ đón hoặc thiếu ngày hợp lệ. Các chỉ số vận hành từ `meta` ở P5 giữ phạm vi lần chạy hoặc tệp.

---

## 4. Thiết kế từng trang và phương án triển khai

Thẻ KPI dùng `card`. Các bộ lọc riêng từng trang nằm trong vùng bên phải tiêu đề. Các ảnh dưới đây là thiết kế ban đầu, xem mục 2.2 để xác định vị trí hiện tại.

### Trang 1 (`P1`) — Tổng quan Điều hành & Tăng trưởng (`CB01`, `CB08`, `MR04` + Tooltip `T1`)

![Trang 1 — Tổng quan Điều hành và Tăng trưởng](./dashboard_mockups/01_P1_Tong_Quan_Dieu_Hanh.png)

- **Câu hỏi nghiệp vụ cốt lõi:** Toàn hệ thống vận hành bao nhiêu chuyến xe, phục vụ bao nhiêu hành khách, thu về bao nhiêu doanh thu thuần; tốc độ tăng trưởng cùng kỳ (YoY / MoM) và chất lượng dữ liệu ra sao?
- **Kết quả đối soát.** Tháng 10/2022 đạt đỉnh 3.675.384 chuyến. Năm 2023 đạt 38.310.128 chuyến (giảm 3,4% so với 2022) và 1.099.353.154,52 USD thuần (tăng 27,4%). Bình quân mỗi chuyến hợp lệ tăng từ 19,81 USD năm 2021 lên 28,99 USD năm 2023. Trong kỳ 2021–2023, tỷ lệ sạch DQ là **97,70%** và doanh thu thuần cao hơn doanh thu gộp 12.712.365,01 USD do phần bị loại có tổng âm. Tính trên **toàn kho**, tỷ lệ sạch là **97,69%**.

| Mã | Loại Visual Power BI | Nguồn | Trục & Giá trị (DAX) | OLAP & Tương tác |
| :---: | :--- | :---: | :--- | :--- |
| **KPI** | 5 thẻ | `A1` | `[Trips]`, `[Passengers]`, `[Revenue Net]`, `[Avg Revenue per Trip]`, `[DQ Clean Rate %]` | Nhận năm, tháng và quận. DQ sạch để trống khi không có chuyến. |
| **1.1** | **Clustered Column + Average Reference Line** | `A1` | Trục: phân cấp `dim_date` và `dim_month` (**Năm → Quý → Tháng → Ngày**); Giá trị: Field Parameter (`[Trips]` \| `[Passengers]`); Màu cột: `[Peak Month Bar Color]` (đỉnh tô Vàng `#F5C518`) | **Roll-up / Drill-down 4 cấp** · `[Average Volume in Period]` theo chỉ tiêu và kỳ chọn, mặc định 3,02 triệu chuyến/tháng |
| **1.2** | **Line Chart (Multi-Year YoY Overlay)** | `A1` | `dim_month[month_number]`, `[Revenue Net]` theo năm. Năm 2023 vàng, 2022 ô-liu, 2021 xám nét đứt. | Giữ ba năm để so sánh khi lọc năm/tháng, vẫn nhận quận. T1 ghi số năm nếu ngữ cảnh chỉ xác định tháng. |
| **1.3** | **Clustered Column (Diverging Conditional)** | `A1` | Trục: `dim_month[year_month]`; Giá trị: Field Parameter (`[Revenue Net MoM %]` \| `[Trips MoM %]`); Màu điều kiện: `>= 0` Xanh `#2B8A4B`, `< 0` Đỏ `#D04A3F` | Làm rõ tính mùa vụ (tăng mạnh T3/T10, giảm T1/T7–T8) |
| **1.4** | **Donut Ring + Compact Annual Table (Data Bars)** | `A1` | Donut: `[DQ Clean Rate %]` vs `[DQ Issue Rate %]`; Bảng theo `year_number`: `[Trips]`, `[Revenue Gross]`, `[Revenue Net]` và thanh SVG `[Annual Revenue Bar]` ở cột riêng, `[Revenue Excluded]`, `[Valid Trips %]` | Chọn dòng Năm → **Filter** `1.1`, `1.3` (`None` với `1.2`) |

---

### Trang 2 (`P2`) — Phân tích Doanh thu & Cơ cấu Giá cước (`CB02`, `MR02`, `MR03`, `MR05B`)

![Trang 2 — Phân tích Doanh thu và Cơ cấu Giá cước](./dashboard_mockups/02_P2_Doanh_Thu_va_Gia_Cuoc.png)

- **Câu hỏi nghiệp vụ cốt lõi:** Doanh thu phân bổ ra sao theo Quận và Nhà cung cấp (Vendor) tại một thời điểm cụ thể? Vì sao số chuyến đi ngang nhưng doanh thu/chuyến lại tăng mạnh (`MR03`)? Vì sao doanh thu Tháng 6 giảm so với Tháng 5 (`MR02`)?
- **Nhận định thực tế từ kho 36 tháng:**
  - **MR03 (2022 → 2023).** Doanh thu mỗi chuyến hợp lệ tăng 7,09 USD (21,90 → 28,99 USD). Phần cước cơ bản tăng 4,90 USD, chiếm 69,1% mức tăng tổng. Tiền boa tăng 0,79 USD. Hai mục Extra và MTA+Improvement cùng tăng 1,24 USD. Phép phân rã đo mức đóng góp, chưa tách riêng tác động của chính sách giá.
  - **MR02 (tháng 5 → tháng 6/2023).** Doanh thu thuần giảm từ 102.566.426,05 xuống 96.562.924,78 USD, giảm 6.003.501,27 USD (5,85%). Bình quân mỗi chuyến hợp lệ tương ứng là 29,47 và 29,48 USD. Tháng 6 ít hơn một ngày và số chuyến bình quân ngày giảm khoảng 2,7%.

| Mã | Loại Visual Power BI | Nguồn | Trục & Giá trị (DAX) | OLAP & Tương tác |
| :---: | :--- | :---: | :--- | :--- |
| **KPI** | 4 thẻ | `A1` | `[Revenue Net]`, `[Avg Revenue per Trip]`, `[Fare per Mile]`, `[May vs Jun Delta %]` | Ngày đồng bộ P2–P3, hãng đồng bộ P1–P3. MR02 và MR03 tính trọn kỳ, bỏ ngày và thứ trong tuần. |
| **2.1a / 2.1b** | **Waterfall**, chuyển bằng bookmark | `A1` + `fare_driver_bridge` | **MR03** so sánh cả năm 2023 với 2022. **MR02** trừ doanh thu tháng 5 khỏi tháng 6 của năm gần nhất trong tập chọn. Cả hai phân rã 7 mục, gồm phần điều chỉnh. | Cả hai nhận quận và hãng, bỏ lọc tháng và ngày. MR03 bỏ thêm lọc năm. Tăng xanh, giảm đỏ. |
| **2.2** | **Stacked Bar Chart (Quận × Hãng)** | `A1` | `dim_zone[BoroughName]` → `dim_zone[ZoneLabel]`, `DimVendor[VendorName]`, `[Revenue Net]` | Giữ nhóm `Unknown` như KPI và 2.3. Nhóm này đóng góp 46.684.300,92 USD trong kỳ. Xem theo giờ ở 3.3. |
| **2.3** | **Matrix Heatmap (Quận × Tháng)** | `A1` | Hàng `BoroughName` → `ZoneLabel`, cột `year_number` → `month_number`, giá trị `[Revenue Net]` gồm cả `Unknown`. Bản gốc yêu cầu viền T5–T6. Bản triển khai nhấn bằng màu chữ `[Comparison Month Ink]`. | Roll-up và drill-down trên hai trục. Tại cấp khu vực có thể mở D1. |

---

### Trang 3 (`P3`) — Bản đồ Không gian, Nhịp độ & Tuyến Lộ trình (`CB04`, `CB06`, `CB07`, `MR05`, `MR05B_GIO`, `CB02` cấp giờ)

![Trang 3 — Bản đồ Không gian, Nhịp độ và Tuyến Lộ trình](./dashboard_mockups/03_P3_Khong_Gian_Nhip_Do_Tuyen.png)

- **Câu hỏi nghiệp vụ cốt lõi:** Nhu cầu đón/trả khách tập trung ở những vùng không gian nào (`MR05a`), vận hành theo nhịp ngày–giờ nào (`CB04`), khung giờ nào mang lại doanh thu cao nhất theo từng quận/hãng (`MR05B_GIO`, `CB02` cấp giờ) và đâu là Top N tuyến lộ trình phổ biến nhất (`CB07`)?
- **Kết quả đối soát.** Trong kỳ 2021–2023, Upper East Side South có 5.204.286 lượt đón, JFK Airport có 4.932.654 và LaGuardia Airport có **3.075.836**. Trong khung 18–19h, thứ Năm dẫn đầu với 1.228.385 lượt đón, sau đó là thứ Tư (1.223.769) và thứ Sáu (1.193.305). Tám tuyến phổ biến nhất có tốc độ 6,04–8,41 mph và doanh thu 11,70–14,52 USD/chuyến. Hạng 7 và 8 là hai chiều Lincoln Square East ↔ Upper West Side South.

| Mã | Loại Visual Power BI | Nguồn | Trục & Giá trị (DAX) | OLAP & Tương tác |
| :---: | :--- | :---: | :--- | :--- |
| **KPI** | 4 thẻ | `A3`, `A6` | `[Pickups]`, `[Dropoffs]`, `[Busiest Hour]`, `[Top 1 Route Trips]` | Ba chỉ tiêu đầu chỉ xét khu vực có `is_nyc_zone`, KPI tuyến xét `is_nyc_route`. Ma trận 3.2 và biểu đồ 3.3 gồm cả `Unknown`. |
| **3.1** | **Map** chuẩn của Power BI. Thiết kế ban đầu dùng Azure Maps. | `A3` + `dim_zone` | Tọa độ tâm vùng từ PostGIS, kích thước theo `[Zone Trips by Role]`, màu theo `[Trips per km2]`. Chỉ vẽ khu vực xác định có tọa độ. | Đổi vai trò đón/trả, mở D1 theo `ZoneLabel`. Bản đồ chuẩn vẫn phụ thuộc khả năng tải nền bản đồ trong Desktop. |
| **3.2** | **Matrix Heatmap (7 thứ × 24 giờ)** | `A3` | `[Rhythm Trips]` theo `dim_date[DayName]` và `dim_hour[time_band]` → `hour_label`. Thiết kế gốc dùng A4. A3 giữ được bộ lọc quận và hãng, A4 dùng đối chứng khi bỏ hai bộ lọc này. | Roll-up và drill-down khung giờ → giờ, đổi vai trò đón/trả. |
| **3.3** | **Area-Line Multi-Borough Chart (00h–23h)** | `A2` | Trục X: `dim_hour[hour_label]`; Legend: `BoroughName`; Giá trị: Field Parameter (`[Revenue Net Hourly]` \| `[Trips Hourly]`) | Kết hợp Slicer **Vendor** trả lời trọn `CB02` cấp giờ & `MR05B_GIO` |
| **3.4** | **Thanh ngang và hai điểm đánh dấu** trong bảng Power BI | `A6` + `dim_route` + `dim_zone` | `[Route Performance SVG]` vẽ chiều dài theo `[Route Trips]` so với tuyến đứng đầu. Chấm tròn ô-liu biểu thị tốc độ trên thang 0–60 mph, hình thoi hổ phách biểu thị thu trên thang 0–150 USD/chuyến. Số liệu gốc hiển thị ở các cột riêng. | Lọc `is_nyc_route`, xếp hạng `route_display`. Top 5/8/10/15/20, mặc định 10. Mở D1 theo điểm đón `ZoneLabel`. |

---

### Trang 4 (`P4`) — Hành vi Chuyến đi, Thanh toán & Hiệu suất Biểu phí (`CB03`, `CB05`, `MR01`)

![Trang 4 — Hành vi Chuyến đi, Thanh toán và Biểu phí](./dashboard_mockups/04_P4_Hanh_Vi_Thanh_Toan_Bieu_Phi.png)

- **Câu hỏi nghiệp vụ cốt lõi:** Cơ cấu hình thức thanh toán dịch chuyển thế nào theo tháng và quận (`CB03`)? Phân khúc nhóm khách × biểu phí × dải cự ly nào chiếm ưu thế (`CB05`)? Biểu phí nào có vận tốc nhanh nhất và tỷ lệ tiền boa cao nhất (`MR01`)?
- **Kết quả đối soát.** Thẻ tín dụng chiếm 75,71% kỳ 2021–2023, tiền mặt chiếm 19,14%. Tỷ lệ thẻ là 68,22% vào tháng 01/2021, đạt đỉnh **79,26% tháng 02/2023**, sau đó còn **76,25% tháng 12/2023**. Có 77.583.609 chuyến một khách (71,26%), trong đó 42.552.068 chuyến có cự ly lớn hơn 0 và không quá 2 dặm. Trong **5 nhóm hiển thị** ở 4.2 và 4.4, Standard rate có tỷ lệ tip cao nhất (23,84%) và tốc độ thấp nhất (10,59 mph). Nassau or Westchester có tốc độ cao nhất (29,30 mph).

| Mã | Loại Visual Power BI | Nguồn | Trục & Giá trị (DAX) | OLAP & Tương tác |
| :---: | :--- | :---: | :--- | :--- |
| **KPI** | 4 thẻ | `A5`, `A7` | `[Tip Rate Profile %]`, `[Avg Speed Profile mph]`, `[Credit Card Share %]` (`A7`), `[Avg Distance Profile]` & `[Avg Passengers Profile]` | Biểu phí, nhóm khách, cự ly chỉ lọc hồ sơ chuyến A5. Biểu đồ 4.1 và KPI thẻ dùng A7. |
| **4.1** | **Cột chồng 100%** theo lựa chọn đã thống nhất, thay biểu đồ vùng 100% ban đầu | **`A7`** | `dim_month[year_month]` → `dim_zone[BoroughName]`, phân nhóm `DimPaymentType`, giá trị `[Payment Trips]` | Giữ trục Tháng → Quận. Tooltip T1 nhận đúng tháng và hiển thị tổng tháng của các phương thức. |
| **4.2** | **Quadrant Bubble Scatter Plot** | `A5` | Mỗi điểm là một biểu phí. Trục X là `[Tip Rate Profile %]`, trục Y là `[Avg Speed Profile mph]`, kích thước theo `[Trips Profile]`. 4.2 và 4.4 loại `Group ride` và nhóm không xác định. | `[Reference Tip]` và `[Reference Speed]` là trung bình cộng của các nhóm đang chọn có chuyến, mỗi nhóm một trọng số bằng nhau. Chọn điểm để lọc 4.3 và 4.4. |
| **4.3** | **Hierarchy Treemap (3 cấp)** | `A5` | Group: **`DimPassengerGroup` → `DimRateCode` → `DimDistanceBand`**; Values: `[Trips Profile]`; Tooltip: `[Avg Revenue per Trip Profile]`, `[Avg Distance Profile]` | **Roll-up / Drill-down 3 cấp** thay thế hoàn toàn Matrix trùng lặp của v1.0 |
| **4.4** | **Clustered Horizontal Bar (Ranked)** | `A5` | Xếp `DimRateCode[RateCodeName]` giảm dần theo vận tốc. `[Speed with Revenue]` giữ nguyên giá trị số của `[Avg Speed Profile mph]`, ghép `[Profile Revenue Label]` theo USD/chuyến trong định dạng động. Giữ tooltip chi tiết. | Top 1 của tập chọn (mặc định `Nassau or Westchester`) tô Vàng, `JFK` tô Ô-liu, còn lại Xám |

---

### Trang 5 (`P5` — MỚI) — Giám sát Vận hành Pipeline ETL & Chất lượng Kho (`DataOps`)

![Trang 5 — Giám sát Vận hành Pipeline ETL và Chất lượng Kho](./dashboard_mockups/05_P5_Giam_Sat_Pipeline_ETL_DataOps.png)

- **Mục tiêu.** Theo dõi tiến độ theo lượt chạy, lịch sử nạp theo tệp, mã SHA-256 và chất lượng dữ liệu chuyến xe.
- **Nguồn dữ liệu.** Các KPI vận hành, 5.1, 5.2 và 5.4 dùng 5 bảng/view `meta` gồm `v_pipeline_run_summary`, `pipeline_step_run`, `file_manifest`, `etl_watermark` và `dq_rule_config`. Biểu đồ 5.3 tính tỷ lệ chuyến có cờ DQ từ `mart.agg_trip_daily` (A1) theo thời gian chuyến xe.

| Mã | Loại Visual Power BI | Nguồn | Trục & Giá trị (DAX) | OLAP & Tương tác |
| :---: | :--- | :---: | :--- | :--- |
| **KPI** | 5 thẻ | `meta.*` | `[ETL Pass Label]` (3 / 3 PASS), `[ETL Published Files Label]` (36 / 36), `[ETL Total Fact Rows]` (108.870.632), `[ETL Latest Inc Label]` (42,3 phút), `[ETL Active Rules Label]` (26 quy tắc) khi chưa lọc. | Pipeline và trạng thái lọc lượt chạy. Schema lọc tệp. Tập rỗng hiện “Không có lượt chạy” hoặc “Không có tệp”. Chỉ hiện PASS khi có ít nhất một lượt và tất cả đều thành công. |
| **5.1** | **Thanh ngang so sánh thời lượng** | `meta.pipeline_step_run` và `meta.v_pipeline_run_summary` | Phân cấp Pipeline → Lượt chạy → Block → Tệp, thời lượng `[ETL Step Duration Min]`, chú giải phân biệt lượt chạy. | Thiết kế gốc yêu cầu nhấn xanh `quality_audit_and_tests` để so sánh 16,2 và 3,0 phút. Cột `run_series` tách riêng bước này của lượt 3 để nhấn xanh, thời lượng vẫn tính từ thời điểm bắt đầu và kết thúc thực tế. Mở tới `file_id` khi có dữ liệu tệp. |
| **5.2** | **Clustered Column (36-File Manifest Timeline)** | `meta.file_manifest` | Trục X dùng `file_id` theo thứ tự 36 tệp từ 01/2021 đến 12/2023, giá trị `[ETL Total Fact Rows]`. Màu theo đợt & schema (`Full v1` Xám, `Full v2` Xám ô-liu, `Incremental` Vàng) | Vạch chia mốc đổi tên cột `Airport_fee` (T02/2023) & mốc chuyển sang Incremental |
| **5.3** | **Area-Line Chart (DQ Health Trend)** | `A1` | `[DQ Issue Rate %]` tính theo tổng số chuyến có cờ chia tổng số chuyến. Phân cấp Năm → Tháng. | Nhận năm, tháng dùng chung và độc lập với bộ lọc ETL. |
| **5.4** | **Audit Table + Watermark Status Banner** | `meta.v_pipeline_run_summary` + `meta.etl_watermark` | Cột: `run_id`, đợt nạp, `run_status` (màu chữ và nền ô theo trạng thái, thiết kế gốc dùng nhãn bo tròn), `success_steps`, `total_rows_out`, `total_quarantine_rows`, `[ETL Run Duration Formatted]`, `finished_at`; Banner đáy hiển thị `LSET` và trạng thái `active_run_id` | Bấm chọn 1 `run_id` → **Filter** biểu đồ `5.1` để soi từng bước của phiên đó |

---

### Trang `D1` (Drill-through) — Hồ sơ Chi tiết Khu vực (`Zone Deep-Dive Profile`)

![Trang D1 — Hồ sơ Chi tiết Khu vực JFK Airport (Drill-through)](./dashboard_mockups/06_D1_Drill_Through_Chi_Tiet_Khu_Vuc.png)

- **Cách kích hoạt.** Chọn cấp khu vực trong ma trận 2.3 (P2), bong bóng trên bản đồ 3.1 hoặc điểm đón của tuyến ở 3.4 (P3). Chuột phải vào mục có `dim_zone[ZoneLabel]` rồi chọn **Drill through → Chi tiết Khu vực**. D1 giữ bộ lọc nguồn và có nút ← quay lại. `ZoneLabel` phân biệt các khu vực trùng tên mà `ZoneName` gốc có thể gộp chung.
- **JFK Airport (`ZoneKey = 132`, Queens).** Có 4.932.654 lượt đón và 1.251.928 lượt trả. Dòng ròng bằng trả trừ đón, tương ứng **−3.680.726**. Doanh thu thuần 333.527.411,25 USD, bình quân 68,60 USD/chuyến hợp lệ. Từ 14h đến hết 23h ghi nhận 3.162.349 lượt đón, đỉnh lúc 16h với 339.931 lượt. Dữ liệu chuyến xe chưa đủ để quy kết biến động này cho lịch bay.

| Mã | Loại Visual Power BI | Nguồn | Nội dung hiển thị |
| :---: | :--- | :---: | :--- |
| **D1.0** | 5 Zone KPI Cards | `A1`, `A3` | `[Pickups]`, `[Dropoffs]`, `[Net Flow]`, `[Revenue Net]`, `[Avg Revenue per Trip]` (+ mật độ `/km²` ở footer) |
| **D1.1** | **Area Trend Chart** | `A1` | `[Trips]` theo `dim_month[year_month]` (Drill `Năm → Tháng`) |
| **D1.2** | **Clustered Column (24h Pickup vs Dropoff)** | `A3` | Trục `dim_hour[hour_label]`; 2 chuỗi `[Pickups]` (Vàng) & `[Dropoffs]` (Xám) nhận diện bản chất vùng nguồn hay vùng đích |
| **D1.3** | **Thanh ngang xếp hạng điểm đến** | `A6` | `DestinationAxis[dropoff_zone_display]`, mặc định Top 8, chọn riêng với P3.4. `[Destination Volume]` giữ số chuyến, ghép `[Destination Detail]` gồm tốc độ và USD/chuyến trong định dạng động. Trục điểm đến độc lập lấy nhãn từ `dim_route`. Chỉ số loại bộ lọc tuyến nguồn, áp lại từng điểm đến, giữ khu vực đón, thời gian và hãng khi vào từ P3.4. |
| **D1.4** | **Donut Chart (Thanh toán của Khu vực)** | **`A7`** | `[Payment Trips]` theo `DimPaymentType` (tô Vàng cho `Credit Card`, Xám cho `Cash`) |

---

### Trang D2 · Chi tiết chuyến theo tháng

**D2 · Chi tiết chuyến** nhận tháng từ `dim_month[year_month]`. Trên P1, nhấp chuột phải vào một cột tháng ở biểu đồ 1.1 hoặc 1.3 rồi chọn **Truy xuất nguồn gốc → Chi tiết chuyến**. Nếu biểu đồ đang ở cấp năm hoặc quý, đi xuống cấp tháng trước. Cũng có thể dùng điểm dữ liệu ở cấp tháng trên P4.1, P5.3 và D1.1. Khi chọn một phần cột trên P4.1, ngữ cảnh có thể bao gồm cả phương thức thanh toán.

Mỗi dòng ứng với một `TripKey`, gồm ngày giờ đón và trả theo phút, khu vực, số khách, khoảng cách, thời lượng, tổng tiền, tiền boa, thanh toán và hãng. D2 dùng **DirectQuery** đọc [`mart.v_trip_detail`](../dbt_project/models/marts/bi/v_trip_detail.sql) trên PostgreSQL `DW_DB`. View này nối `dds.FactTaxiTrip` với các bảng chiều và dùng quyền đọc của người truy vấn. Với kho đã nạp, tạo view bằng `dbt run --select v_trip_detail --profiles-dir .` trong thư mục `dbt_project` của môi trường dbt. Khi dựng mới, bước `tag:bi_mart` đã bao gồm view này. Máy xem cần kết nối được cơ sở dữ liệu và có quyền đọc Fact cùng các bảng chiều. Giới hạn thêm theo ngày để giảm thời gian truy vấn. Sau khi ETL cập nhật dữ liệu, số liệu trực tiếp có thể khác số tổng đã nhập cho đến khi làm mới mô hình.

**Kiểm tra trên dữ liệu 03/2022.** Từ P1 với các bộ lọc khác đã xóa, so sánh số chuyến với 3.627.891 và doanh thu thuần với 75.046.179,62 USD. Thu hẹp về 01/03/2022 để đối chiếu 113.959 chuyến. Mã `202203000000001` có điểm đón Flatiron, điểm trả Seaport và tổng tiền 13,80 USD.

## 5. Tổng hợp kỹ thuật OLAP và tính năng nâng cao

| Kỹ thuật OLAP / Power BI | Vị trí triển khai cụ thể | Mục đích phân tích |
| :--- | :--- | :--- |
| **Roll-up / Drill-down** | `1.1` (`Năm→Quý→Tháng→Ngày`) · `2.3` (`Quận→Zone` & `Năm→Tháng`) · `3.2` (`Khung giờ→24h`) · `4.1` (`Tháng→Quận`) · `4.3` (`Nhóm khách→Biểu phí→Cự ly`) · `5.3` (`Năm→Tháng`) · `5.1` (`Pipeline→Lượt chạy→Block→Tệp`) | Chuyển đổi linh hoạt giữa góc nhìn chiến lược vĩ mô và tác nghiệp chi tiết |
| **Drill-through** | `2.3` (P2), `3.1` và `3.4` (P3) → `D1` theo `dim_zone[ZoneLabel]` (`Keep all filters`) | Phân biệt 266 khóa khu vực, gồm các khu vực trùng tên. |
| **Field Parameters** | `1.1` (`Chuyến \| Khách`) · `1.3` (`Doanh thu \| Chuyến`) · `3.3` (`Doanh thu giờ \| Chuyến giờ`) | Giảm số lượng biểu đồ dư thừa, tăng mật độ thông tin mà vẫn giữ trang thoáng |
| **Slicer Vai trò động** | `3.1` & `3.2`: Toggle `[Đón khách \| Trả khách]` qua bảng ngắt kết nối `role_selector` | Đổi toàn bộ bản đồ PostGIS & Heatmap 7×24h giữa chiều Đón và chiều Trả trong 1 cú click |
| **Bookmark và đặt lại** | P2 chuyển giữa MR03 và MR02. Thanh bên xóa lọc chung, góc phải đặt lại lọc riêng. | Nút × trên P2, P3 chỉ xóa ngày. |
| **Dynamic Top-N Parameter** | `3.4` và `D1.3` dùng `TopN_Parameter` (5, 8, 10, 15, 20) | Hai lựa chọn độc lập. Mặc định P3 là 10 tuyến và D1 là 8 điểm đến. |
| **Report Tooltip Page T1** | `1.1`, `1.2`, `1.3`, `2.3`, `4.1`, `D1.1` | Tiêu đề động và sáu KPI căn giữa trong khung 240 × 184. Khi thiếu kỳ so sánh, MoM/YoY hiện “Không đủ kỳ”. |
| **Conditional Highlight** | `1.1`, `1.3`, `2.3`, `3.2`, `3.4`, `4.4`, `5.1` | Tự động tô Vàng Top #1 / Xanh–Đỏ âm dương / thang nhiệt tuần tự |
| **Sync Slicers** | Năm và tháng P1–P5, quận và hãng P1–P3, ngày P2–P3. | Nhóm riêng của mỗi trang giữ trạng thái độc lập. |

---

## 6. Công thức DAX và ca kiểm tra

Các công thức thực thi nằm trong [`_Measures.tmdl`](../dashboard/dashboard.SemanticModel/definition/tables/_Measures.tmdl). Khi thay đổi chỉ số, sửa tại mô hình và kiểm lại theo [báo cáo đối soát chính thức](./verification_reports/Doi_Soat_Dashboard_Chinh_Thuc.md). Các đoạn DAX dưới đây là truy vấn đọc bằng DAX Query View trên mô hình hiện có.

| Nhóm | Chỉ số và điều kiện cần giữ |
| --- | --- |
| A7 · P4.1, D1.4 | `[Payment Trips]` cộng số chuyến từ `agg_payment_monthly`. Mẫu số của `[Credit Card Share %]` bỏ bộ lọc `DimPaymentType` và giữ các điều kiện thời gian, khu vực, hãng đang áp dụng. |
| P1 | `[Peak Month Bar Color]` và `[Average Volume in Period]` theo chỉ tiêu đang chọn. `[Annual Revenue Bar]` so với năm có doanh thu thuần lớn nhất trong tập chọn. |
| P3.4, D1.3 | Hai bộ lọc tương ứng là `[Is In Top N Routes] = 1` và `[Is In Top N Destinations] = 1`. Chỉ lấy hạng có giá trị và số chuyến dương. |
| P2 | `[MR03 Delta Per Trip 22_23]` so sánh hai năm đủ kỳ. `[MR02 Delta May_Jun]` và `[May vs Jun Delta %]` dùng năm gần nhất trong tập chọn. Dòng “Khác & Điều chỉnh” giữ tổng 7 cấu phần bằng chênh lệch cần phân rã. |
| P5 | `[ETL Total Runs]` dùng `COALESCE` để trả 0 khi tập trống. `[ETL Success Runs]` dùng `KEEPFILTERS` để lấy giao giữa bộ lọc trạng thái hiện hành và `SUCCESS`. `[ETL Latest Inc Duration Min]` lấy lần nạp tăng thành công gần nhất theo `finished_at`. |

**Kiểm tra P5 với dữ liệu hiện có.** Kho đang có ba lần chạy thành công. Truy vấn sau phải trả nhãn “3 / 3 PASS” khi chọn `SUCCESS` và “Không có lượt chạy” khi chọn `FAILED`. Nếu về sau có lượt thất bại thật, nhãn thứ hai phải cho số thành công bằng 0 trên số lượt thất bại đã chọn, không kèm PASS.

```dax
EVALUATE
UNION (
    CALCULATETABLE (
        ROW ( "Trạng thái", "SUCCESS", "Nhãn", [ETL Pass Label], "Màu", [ETL Pass Color] ),
        v_pipeline_run_summary[run_status] = "SUCCESS"
    ),
    CALCULATETABLE (
        ROW ( "Trạng thái", "FAILED", "Nhãn", [ETL Pass Label], "Màu", [ETL Pass Color] ),
        v_pipeline_run_summary[run_status] = "FAILED"
    )
)
```

**Kiểm tra P2 theo quận.** DAX Query View cần điều kiện năm tường minh. Với bộ dữ liệu này, tổng doanh thu thuần của bảy nhóm phải bằng 2.571.171.264,54 USD, gồm 46.684.300,92 USD ở `Unknown`.

```dax
EVALUATE
SUMMARIZECOLUMNS (
    dim_zone[BoroughName],
    TREATAS ( { 2021, 2022, 2023 }, dim_month[year_number] ),
    "Doanh thu thuần", [Revenue Net]
)
```

---

## 7. Phân Công Triển Khai Cho Nhóm (Mỗi Thành Viên 2 Trang — Tối Ưu Theo Thế Mạnh)

| Thành viên | Trang phụ trách (2 trang / người) | Đầu việc triển khai cụ thể trên Power BI Desktop | Mốc kiểm tra hoàn tất |
| :--- | :--- | :--- | :--- |
| **Tú (TTU)** | **P1** (Trang đầu) + **P5** (Trang cuối) *(kèm Tooltip `T1`)* | Kết nối bổ sung 5 bảng `meta`, dựng khung **Sidebar trái** chuẩn, dựng **P1 (Tổng quan & Tăng trưởng + T1)** và **P5 (Giám sát Pipeline ETL & DataOps)**; ghép thành file `.pbix` tổng | Khớp `CB01`, `CB08`, `MR04`, Tooltip `T1` và số liệu thật 3 phiên `mage_run_1..3` |
| **Bình (NBINH)** | **P2** + **P4** *(2 trang giữa — Doanh thu & Hành vi)* | Dựng template `.pbit` chung (Import `mart A1–A7`, áp `powerbi_theme_nyc_yellow_taxi.json`, dùng mô hình `_Measures.tmdl`); dựng **P2 (Doanh thu + Waterfall MR02/MR03)** và **P4 (Thanh toán `A7`, Scatter `MR01`, Treemap `CB05`)** | Khớp `CB02`, `CB03`, `CB05`, `MR01`, `MR02`, `MR03`, `MR05B` |
| **Tinh (STINH)** | **P3** + **D1** *(2 trang giữa — Không gian & Drill-through)* | Dựng **P3 (Bản đồ tâm vùng PostGIS + Heatmap 7×24h + Xu hướng giờ + Combo Top N Tuyến)** và **D1 (Drill-through Hồ sơ Chi tiết Khu vực)** kế thừa bộ lọc từ `P2`/`P3` | Kiểm tra toggle `[Đón \| Trả]`, Dynamic Top-N và Drill-through `P2/P3 → D1` kèm nút Quay lại |

**Quy trình phối hợp ban đầu của nhóm**
1. **Bước 1 (Bình):** Tạo file template chung `NYC_Yellow_Taxi_Template.pbit` (kết nối `mart A1–A7` + 5 Dim `dds` + 5 bảng `meta`, áp theme JSON, dán đủ DAX và tạo sẵn khung Sidebar trái) rồi gửi cho Tú và Tinh.
2. **Bước 2 (Song song cả 3 người):** Mở cùng file `.pbit` → **Tú** làm `P1 + T1 + P5`, **Bình** làm `P2 + P4`, **Tinh** làm `P3 + D1` (bám đúng bố cục & màu sắc trong `docs/dashboard_mockups/`).
3. **Bước 3 (Tú ghép tổng và rà soát).** Kiểm tra nguồn dữ liệu, mô hình, bộ lọc đồng bộ, bookmark và drill-through P2/P3 → D1 sau khi ghép. Lưu PBIX từ dự án đã kiểm tra.
