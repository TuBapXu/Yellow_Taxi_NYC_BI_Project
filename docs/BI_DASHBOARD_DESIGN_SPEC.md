# Bản Thiết Kế Nâng Cấp Hệ Thống Dashboard Power BI — NYC Yellow Taxi (v2.0)

> **Phiên bản:** 2.0 (Nâng cấp từ thiết kế v1.0 của Bình · Đồng bộ 100% với kho 36 tháng `DW_DB` — `108.870.632` chuyến xe, tầng `mart` `A1–A7` chỉ `265 MB` và tầng quản trị `meta`)  
> **Phạm vi đáp ứng:** Đầy đủ **100% yêu cầu cơ bản (80%)**, **100% yêu cầu phân tích mở rộng & nâng cao (15%)** trong đề bài `CSC12107 — cq_BI_PROJECT_LAB_2627.pdf`, bổ sung **Trang Giám sát Pipeline ETL & DataOps (P5)**  
> **Bộ giao diện đính kèm:** `docs/powerbi_theme_nyc_yellow_taxi.json` (Import trực tiếp vào Power BI Desktop) · 6 ảnh mockup độ phân giải cao kết xuất từ dữ liệu thật 36 tháng trong `docs/dashboard_mockups/`

---

## 1. Tóm Tắt Nâng Cấp So Với Bản v1.0 & Ma Trận Phủ Đề Bài

Bản thiết kế v1.0 của Bình đã thiết lập nền tảng nghiệp vụ rất chặt chẽ (tách quyền sở hữu câu hỏi, tính toán cộng tính trên `mart`, không Import Fact 108M dòng). Phiên bản **v2.0** giữ nguyên 100% tính đúng đắn của công thức KPI nhưng **nâng cấp toàn diện về trải nghiệm thị giác (UX), kể chuyện dữ liệu (*Storytelling with Data*), độ đa dạng biểu đồ, năng lực OLAP và tính hoàn chỉnh DataOps**:

| Khía cạnh | Bản v1.0 (Trước nâng cấp) | Bản v2.0 (Nâng cấp BA/DA chuyên sâu) | Giá trị mang lại |
| :--- | :--- | :--- | :--- |
| **Bảng màu & Nhận diện** | Xanh dương công sở (`#257DE0`) + 8 màu cầu vồng | **Kem ấm `#FDFBF2` + Vàng NYC Taxi `#F5C518` + Xám trung tính `#C8C9CC`** + Ô-liu `#6F7F3C` & Hổ phách `#E59A4B` | Đúng nhận diện NYC Yellow Taxi; áp dụng *Pre-attentive Highlight* (chỉ tô Vàng Top 1/đỉnh để mắt tập trung tức thì) |
| **Điều hướng trang** | Thanh tab nằm ngang trên Header | **Thanh Sidebar cố định bên trái (`224 px`)** chia 2 nhóm: *Phân tích & Vận hành (P1–P5)* và *OLAP Drill-through (D1)* | Gọn không gian dọc cho biểu đồ, cảm giác như sản phẩm BI SaaS thực thụ |
| **Chống trùng biểu đồ** | Lặp 3× Line, 3× Matrix, 3× Table, 2× 100% Stacked Column | **20+ hình thức trực quan khác biệt hoàn toàn giữa 6 trang** (Waterfall Bridge, NYC PostGIS Map, Combo Bar+Dot, Quadrant Scatter, Treemap 3 cấp, Diverging MoM, Stacked Area Stream...) | Mỗi trang có 1 "dấu ấn thị giác" riêng, không trùng lặp nội dung hay kiểu biểu đồ |
| **Giải mã MR02 & MR03** | Cột chồng 7–8 màu khó đọc chênh lệch tuyệt đối | **Waterfall Bridge (`$21,90 → $28,99`)** kèm Bookmark đổi sang `Tháng 5 vs Tháng 6` + đóng khung T5–T6 trên Ma trận nhiệt | Chỉ thẳng nguyên nhân bằng đô-la: **tăng giá cước TLC 12/2022 đóng góp `+$4,90/chuyến` (`69,1%`)** |
| **Tuyến lộ trình CB07** | Bảng văn bản thuần | **Combo Horizontal Bar + Dual-Dot Overlay** (cột = Số chuyến, chấm Ô-liu = Vận tốc, thoi Hổ phách = `$/Chuyến`) + Top-N động | Thể hiện đồng thời 3 chiều định lượng trên cùng 1 visual (lấy cảm hứng từ mẫu thiết kế nhóm chọn) |
| **Đồng bộ bảng `A7`** | Visual 4.1 & D1.4 vẫn trỏ về `A1` | Đồng bộ chính xác sang **`mart.agg_payment_monthly` (`A7`)** | Khả thi 100% với tầng `mart` thực tế đang chạy trong `DW_DB` |
| **Giám sát ETL / DataOps** | Chưa có | **Bổ sung Trang P5 — Giám sát Pipeline & Chất lượng Kho** đọc trực tiếp từ 5 bảng tầng `meta` (`< 1 MB`) | Khép kín câu chuyện từ nguồn Parquet → ETL Mage/dbt → Kho dữ liệu → Power BI |

### Ma trận phủ 100% yêu cầu đề bài `cq_BI_PROJECT_LAB_2627.pdf` (mỗi yêu cầu thuộc đúng 1 trang)

| Trang | Ký hiệu | Đối tượng | Yêu cầu sở hữu | Phép toán OLAP tích hợp |
| :--- | :---: | :--- | :--- | :--- |
| **Tổng quan Điều hành & Tăng trưởng** | **P1** | Ban Giám đốc | `CB01`, `CB08`, `MR04` | Roll-up/Drill-down 4 cấp (`Năm → Quý → Tháng → Ngày`), Field Parameter, Tooltip `T1` |
| **Doanh thu & Cơ cấu Giá cước** | **P2** | Giám đốc Tài chính | `CB02` (Năm/Tháng/Ngày), `MR02`, `MR03`, `MR05B` | Drill-down (`Quận → Zone`, `Năm → Tháng`), Bookmark (`MR03 ↔ MR02`), **Drill-through → `D1`** |
| **Không gian, Nhịp độ & Tuyến Lộ trình** | **P3** | Quản lý Vận hành | `CB04`, `CB06`, `CB07`, `MR05 (5a)`, `MR05B_GIO`, `CB02` (Giờ) | Drill-down (`Khung giờ → Giờ`), Slicer `[Đón \| Trả]`, Dynamic Top-N, Field Parameter, **Drill-through → `D1`** |
| **Hành vi, Thanh toán & Biểu phí** | **P4** | Chuyên viên Phân tích | `CB03`, `CB05`, `MR01` | Roll-up/Drill-down (`Tháng → Quận`; `Nhóm khách → Biểu phí → Cự ly`), Cross-filter |
| **Giám sát Pipeline ETL & DataOps** | **P5** | Kỹ sư Dữ liệu / GV | **Nâng cao (DataOps)** — theo dõi lịch sử nạp, hiệu năng block, SHA-256 & DQ | Roll-up/Drill-down (`Pipeline → Run → Block`), Slicer Pipeline & Schema v1/v2 |
| **Hồ sơ Chi tiết Khu vực** *(ẩn trên menu)* | **D1** | Cả 3 nhóm | **OLAP Drill-through** (không tranh sở hữu yêu cầu) | Kế thừa toàn bộ bộ lọc từ `P2`/`P3` theo `dim_zone[ZoneName]` + nút `← Quay lại` |
| **Tooltip Tháng** *(trang ẩn 320×240)* | **T1** | Dùng chung | Tooltip ngữ cảnh đa chỉ số khi rê chuột lên trục Tháng | Tự động hiển thị `Trips`, `Revenue Net`, `MoM %`, `YoY %`, `Avg $/Trip`, `DQ Clean %` |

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

### 2.2. Khung bố cục chuẩn `1600 × 900` (16:9) với Thanh Sidebar bên trái

```text
┌──────────────────┬────────────────────────────────────────────────────────────────┐
│  [NYC] YELLOW    │  TIÊU ĐỀ TRANG  [Badge]      [Năm▾] [Tháng▾] [Riêng▾] [☰][↺][i]│
│   TAXI BI        ├────────────────────────────────────────────────────────────────┤
│                  │  [ KPI 1 ★ ]   [ KPI 2 ]   [ KPI 3 ★ ]   [ KPI 4 ]   [ KPI 5 ] │
│ PHÂN TÍCH        ├───────────────────────────────────────┬────────────────────────┤
│ ▌ Tổng quan (P1) │                                       │                        │
│   Doanh thu (P2) │           VISUAL TRỌNG TÂM            │       VISUAL 2         │
│   Không gian(P3) │        (Góc trên trái — lớn)          │                        │
│   Hành vi   (P4) ├───────────────────────────────────────┼────────────────────────┤
│   Giám sát  (P5) │                                       │                        │
│                  │              VISUAL 3                 │       VISUAL 4         │
│ DRILL-THROUGH    │                                       │                        │
│   Chi tiết  (D1) ├───────────────────────────────────────┴────────────────────────┤
│ [● DW_DB 36/36]  │  Chú thích kỳ báo cáo & nguồn dữ liệu (mart A1–A7 / meta)      │
└──────────────────┴────────────────────────────────────────────────────────────────┘
```

- **Cách dựng Sidebar trái trong Power BI Desktop (100% native):** Tạo 1 hình chữ nhật (`Shape`, fill `#F8F4E6`, width `224 px`), đặt **Page Navigator** dọc (`Grid layout: 5 rows × 1 column`) kèm **Default/Hover/Selected fill** là `#FFF5C2` + viền trái `#F5C518`, hoặc dùng 5 **Action Buttons (Page navigation)** để kiểm soát icon + dòng phụ đề cực sắc nét. Sau khi hoàn thiện ở P1, **Duplicate page** sang P2–P5 để giữ vị trí khớp từng pixel.

---

## 3. Kiến Trúc Mô Hình Ngữ Nghĩa Power BI (100% Khả Thi Trên `DW_DB`)

Power BI kết nối trực tiếp vào `PostgreSQL` (`DW_DB`) ở chế độ **Import Mode** chỉ nạp **tầng `mart` (`265 MB`) + 5 bảng chiều nhỏ `dds` (`< 1 MB`) + 4 bảng/view `meta` (`< 1 MB`)** — **tuyệt đối không Import bảng `FactTaxiTrip` 22 GB**. Toàn bộ file `.pbix` sau nén VertiPaq chỉ khoảng **`60–90 MB`**, phản hồi thao tác lọc dưới `0,3 giây`.

```mermaid
flowchart LR
    subgraph DIMS["Chiều dùng chung (1-nhiều · Lọc 1 chiều)"]
      DM["mart.dim_month<br/>(122 dòng · Slicer Năm/Tháng)"]
      DD["mart.dim_date<br/>(3.654 dòng)"]
      DH["mart.dim_hour<br/>(25 dòng · 0..23)"]
      DZ["mart.dim_zone<br/>(266 dòng · lat/lon/km²)"]
      DR["mart.dim_route<br/>(54.901 tuyến)"]
      DS["5 Dim dds (<10 dòng)<br/>Vendor · Payment · Rate<br/>Passenger · Distance"]
    end

    subgraph AGGS["7 Bảng Tổng hợp mart (265 MB · Additive Only)"]
      A1["A1 agg_trip_daily<br/>(422K · 111 MB)"]
      A2["A2 agg_trip_hourly<br/>(325K · 23 MB)"]
      A3["A3 agg_zone_activity<br/>(376K · 36 MB)"]
      A4["A4 agg_rhythm<br/>(52K · 4 MB)"]
      A5["A5 agg_trip_profile<br/>(11K · 2 MB)"]
      A6["A6 agg_route_monthly<br/>(923K · 87 MB)"]
      A7["A7 agg_payment_monthly<br/>(39K · 3 MB)"]
    end

    subgraph OPS["Tầng DataOps meta (<1 MB · Độc lập cho P5)"]
      M1["meta.v_pipeline_run_summary"]
      M2["meta.pipeline_step_run"]
      M3["meta.file_manifest"]
      M4["meta.etl_watermark · dq_rule_config"]
    end

    DM --> DD --> A1
    DD --> A4
    DM --> A2 & A3 & A5 & A6 & A7
    DH --> A2 & A3 & A4
    DZ --> A1 & A2 & A3 & A6 & A7
    DR --> A6
    DS --> A1 & A2 & A5 & A7
    M1 --> M2
```

**Lưu ý tránh lỗi vòng lặp mô hình (Circular Dependency) khi nối quan hệ trong Power BI:**
1. `dim_month[month_key]` → `dim_date[month_key]` (1–nhiều) → `agg_trip_daily[pickup_date_key]` và `agg_rhythm[date_key]`. Các bảng grain tháng (`A2, A3, A5, A6, A7`) nối thẳng từ `dim_month[month_key]`.
2. `dim_zone[ZoneKey]` nối **active** tới `agg_route_monthly[pickup_zone_key]`; **không** nối `dim_route` ngược lại `dim_zone`.
3. Tạo 3 bảng tham số ngắt kết nối (Disconnected Tables): `role_selector` (`PICKUP` / `DROPOFF`), `TopN_Parameter` (`5, 10, 15, 20`) và `fare_driver_bridge` (7 dòng thành phần cước cho Waterfall `MR03`/`MR02`).
4. Áp dụng **Report-level Filter** `dim_month[year_number] IN {2021, 2022, 2023}` cho các trang nghiệp vụ `P1–P4` và `D1` (loại `924` bản ghi lệch timestamp ngoài kỳ), đồng thời hiển thị ghi chú minh bạch ở footer P1 bằng measure `[Trips Outside Period]`.

---

## 4. Thiết Kế Chi Tiết Từng Trang Dashboard (Kèm Mockup Dữ Liệu Thật 36 Tháng)

---

### Trang 1 (`P1`) — Tổng quan Điều hành & Tăng trưởng (`CB01`, `CB08`, `MR04` + Tooltip `T1`)

![Trang 1 — Tổng quan Điều hành và Tăng trưởng](./dashboard_mockups/01_P1_Tong_Quan_Dieu_Hanh.png)

- **Câu hỏi nghiệp vụ cốt lõi:** Toàn hệ thống vận hành bao nhiêu chuyến xe, phục vụ bao nhiêu hành khách, thu về bao nhiêu doanh thu thuần; tốc độ tăng trưởng cùng kỳ (YoY / MoM) và chất lượng dữ liệu ra sao?
- **Nhận định thực tế từ kho 36 tháng:** Sản lượng phục hồi mạnh năm 2022 (`+28,3%`, đạt đỉnh `3,68M` chuyến vào `10/2022`), chững lại nhẹ năm 2023 (`-3,4%` YoY còn `38,31M` chuyến), **nhưng doanh thu thuần tăng bùng nổ `+27,4%` lên `$1,10 tỷ`** nhờ mức doanh thu trung bình/chuyến nhảy từ `$19,81` (2021) lên `$28,99` (2023). Toàn kho sạch `97,70%` DQ; doanh thu hợp lệ cao hơn doanh thu nguồn `$12,71M` vì đã loại các giao dịch hoàn tiền âm.

| Mã | Loại Visual Power BI | Nguồn | Trục & Giá trị (DAX) | OLAP & Tương tác |
| :---: | :--- | :---: | :--- | :--- |
| **KPI** | 5 New Card Visuals (với Callout + Reference Label) | `A1` | `[Trips]`, `[Passengers]`, `[Revenue Net]`, `[Avg Revenue per Trip]`, `1 - [DQ Issue Rate %]` | Tự cập nhật theo Slicer Năm/Tháng |
| **1.1** | **Clustered Column + Average Reference Line** | `A1` | Trục: Hierarchy `dim_date` (**Năm → Quý → Tháng → Ngày**); Giá trị: Field Parameter (`[Trips]` \| `[Passengers]`); Màu cột: `[Highlight Peak Color]` (đỉnh tô Vàng `#F5C518`) | **Roll-up / Drill-down 4 cấp** · Đường tham chiếu TB `3,02M/tháng` |
| **1.2** | **Line Chart (Multi-Year YoY Overlay)** | `A1` | Trục: `dim_month[month_number]` (`T1–T12`); Legend: `year_number` (`2023` Vàng đậm, `2022` Ô-liu, `2021` Xám nét đứt); Giá trị: `[Revenue Net]` | Gắn **Report Tooltip Page `T1`** hiển thị MoM/YoY/DQ khi rê chuột |
| **1.3** | **Clustered Column (Diverging Conditional)** | `A1` | Trục: `dim_month[year_month]`; Giá trị: Field Parameter (`[Revenue Net MoM %]` \| `[Trips MoM %]`); Màu điều kiện: `>= 0` Xanh `#2B8A4B`, `< 0` Đỏ `#D04A3F` | Làm rõ tính mùa vụ (tăng mạnh T3/T10, giảm T1/T7–T8) |
| **1.4** | **Donut Ring + Compact Annual Table (Data Bars)** | `A1` | Donut: `1 - [DQ Issue Rate %]` vs `[DQ Issue Rate %]`; Bảng theo `year_number`: `[Trips]`, `[Revenue Gross]`, `[Revenue Net]` (Data Bar), `[Revenue Excluded]`, `[Valid Trips %]` | Chọn dòng Năm → **Filter** `1.1`, `1.3` (`None` với `1.2`) |

---

### Trang 2 (`P2`) — Phân tích Doanh thu & Cơ cấu Giá cước (`CB02`, `MR02`, `MR03`, `MR05B`)

![Trang 2 — Phân tích Doanh thu và Cơ cấu Giá cước](./dashboard_mockups/02_P2_Doanh_Thu_va_Gia_Cuoc.png)

- **Câu hỏi nghiệp vụ cốt lõi:** Doanh thu phân bổ ra sao theo Quận và Nhà cung cấp (Vendor) tại một thời điểm cụ thể? Vì sao số chuyến đi ngang nhưng doanh thu/chuyến lại tăng mạnh (`MR03`)? Vì sao doanh thu Tháng 6 giảm so với Tháng 5 (`MR02`)?
- **Nhận định thực tế từ kho 36 tháng:**
  - **Giải mã `MR03` (`2022 → 2023`):** Doanh thu/chuyến tăng `+$7,09` (`$21,90 → $28,99`), trong đó **tăng giá cước cơ bản TLC cuối 12/2022 đóng góp `+$4,90` (`69,1%`)**, tiền boa tự động tăng theo tỷ lệ cước (`+$0,79`), phụ phí cải thiện hạ tầng & `Extra` tăng thêm `+$1,23`.
  - **Giải mã `MR02` (`T5 vs T6/2023`):** Doanh thu Tháng 6 (`$96,56M`) giảm `-$6,00M` (`-5,85%`) so với Tháng 5 (`$102,57M`) **không phải do giảm giá** (`$/chuyến` giữ nguyên `$29,48` vs `$29,47`), mà do ít hơn 1 ngày lịch (`30` vs `31` ngày) kết hợp sản lượng ngày giảm `-2,7%` đầu hè.

| Mã | Loại Visual Power BI | Nguồn | Trục & Giá trị (DAX) | OLAP & Tương tác |
| :---: | :--- | :---: | :--- | :--- |
| **KPI** | 4 New Card Visuals | `A1` | `[Revenue Net]`, `[Avg Revenue per Trip]`, `[Fare per Mile]`, `[May vs Jun Delta %]` | Lọc theo Slicer Năm / Quận / **Ngày cụ thể (`Between`)** |
| **2.1a / 2.1b** | **Waterfall Chart** *(chuyển bằng 2 nút Bookmark)* | `A1` + `fare_driver_bridge` | **Bookmark `MR03`:** Trục `fare_driver_bridge[Component]` phân rã `TB 2022 → TB 2023` (`+$4,90 Fare`, `+$0,79 Tip`...). **Bookmark `MR02`:** Phân rã chênh lệch doanh thu `T5 → T6` theo 7 khoản phí + chú thích số ngày lịch | Trả lời trực quan bằng giá trị tuyệt đối (`USD`), vượt xa cột chồng 7 màu |
| **2.2** | **Stacked Bar Chart (Quận × Vendor)** | `A1` | Trục Y: `dim_zone[BoroughName]` (Drill → `ZoneName`); Legend: `DimVendor[VendorName]` (`VTS` Vàng/Ô-liu, `CMT` Xám); Giá trị: `[Revenue Net]` | Kết hợp Slicer Ngày/Tháng/Năm đáp ứng trọn `CB02` mọi cấp |
| **2.3** | **Matrix Heatmap (Quận × Tháng)** | `A1` | Hàng: `dim_zone[BoroughName]` → **`ZoneName`**; Cột: `dim_month[year_number]` → **`month_number`**; Giá trị: `[Revenue Net]`, tô nền tuần tự theo từng dòng (đóng khung nổi bật T5–T6) | **Roll-up/Drill-down 2 chiều** · **Chuột phải → Drill-through `D1`** |

---

### Trang 3 (`P3`) — Bản đồ Không gian, Nhịp độ & Tuyến Lộ trình (`CB04`, `CB06`, `CB07`, `MR05`, `MR05B_GIO`, `CB02` cấp giờ)

![Trang 3 — Bản đồ Không gian, Nhịp độ và Tuyến Lộ trình](./dashboard_mockups/03_P3_Khong_Gian_Nhip_Do_Tuyen.png)

- **Câu hỏi nghiệp vụ cốt lõi:** Nhu cầu đón/trả khách tập trung ở những vùng không gian nào (`MR05a`), vận hành theo nhịp ngày–giờ nào (`CB04`), khung giờ nào mang lại doanh thu cao nhất theo từng quận/hãng (`MR05B_GIO`, `CB02` cấp giờ) và đâu là Top N tuyến lộ trình phổ biến nhất (`CB07`)?
- **Nhận định thực tế từ kho 36 tháng:** `Manhattan` (tập trung ở `Upper East Side South` `5,20M` lượt đón & `Midtown`) cùng 2 sân bay `JFK` (`4,93M`) và `LaGuardia` (`3,25M`) tạo thành 3 cực vận tải áp đảo. Đỉnh hoạt động rơi vào **18:00–19:00 Thứ 5 & Thứ 6**; Top 8 tuyến đông nhất đều là các chặng ngắn nội khu Upper East Side – Midtown (`6–8 mph`, `$12–$14/chuyến`).

| Mã | Loại Visual Power BI | Nguồn | Trục & Giá trị (DAX) | OLAP & Tương tác |
| :---: | :--- | :---: | :--- | :--- |
| **KPI** | 4 New Card Visuals | `A3`, `A6` | `[Pickups]`, `[Dropoffs]`, `[Busiest Hour]`, `[Top 1 Route Trips]` | Đồng bộ Slicer Năm / Quận / Vendor / **Top N Tuyến** |
| **3.1** | **Azure Maps (Proportional Bubble Layer)** | `A3` + `dim_zone` | Lat/Lon: `centroid_lat`, `centroid_lon` (PostGIS); Size: `[Zone Trips by Role]`; Màu: `[Trips per km2]` | Toggle **`[Đón khách \| Trả khách]`** (`role_selector`) · **Drill-through → `D1`** |
| **3.2** | **Matrix Heatmap (7 Ngày × 24 Giờ)** | `A4` | Hàng: `dim_date[DayName]` (sort `DayOfWeek`); Cột: `dim_hour[time_band]` → **`hour_key`**; Giá trị: `[Rhythm Trips]` (theo toggle Đón/Trả) | **Roll-up/Drill-down (`Khung giờ → 24 Giờ`)** |
| **3.3** | **Area-Line Multi-Borough Chart (00h–23h)** | `A2` | Trục X: `dim_hour[hour_key]`; Legend: `BoroughName`; Giá trị: Field Parameter (`[Revenue Net Hourly]` \| `[Trips Hourly]`) | Kết hợp Slicer **Vendor** trả lời trọn `CB02` cấp giờ & `MR05B_GIO` |
| **3.4** | **Combo Horizontal Bar + Dual-Dot Overlay** *(Top N Routes)* | `A6` + `dim_route` | Trục Y: `dim_route[route_label]` (lọc `is_nyc_route = TRUE` & `[Route Rank] <= TopN`); Cột: `[Route Trips]` (Top 1 Vàng, #2–N Xám); Điểm phủ: `[Route Avg Speed]` (Ô-liu) & `[Route Avg Rev/Trip]` (Hổ phách) | **Dynamic Top-N Slider (`5/10/15/20`)** · **Drill-through → `D1`** *(Dựng native bằng Clustered Bar + Error Bars markers hoặc Deneb/SVG)* |

---

### Trang 4 (`P4`) — Hành vi Chuyến đi, Thanh toán & Hiệu suất Biểu phí (`CB03`, `CB05`, `MR01`)

![Trang 4 — Hành vi Chuyến đi, Thanh toán và Biểu phí](./dashboard_mockups/04_P4_Hanh_Vi_Thanh_Toan_Bieu_Phi.png)

- **Câu hỏi nghiệp vụ cốt lõi:** Cơ cấu hình thức thanh toán dịch chuyển thế nào theo tháng và quận (`CB03`)? Phân khúc nhóm khách × biểu phí × dải cự ly nào chiếm ưu thế (`CB05`)? Biểu phí nào có vận tốc nhanh nhất và tỷ lệ tiền boa cao nhất (`MR01`)?
- **Nhận định thực tế từ kho 36 tháng:** Thanh toán **Credit Card đạt `75,7%`** (tăng dần từ `69%` đầu 2021 lên gần `80%` cuối 2023), `Cash` còn `19,1%`. Nhóm **Đi 1 mình (`71,3%`)** trên chặng ngắn **`0–2 dặm` (`42,55M` chuyến)** là phân khúc lõi. Trên bản đồ góc phần tư `MR01`, **`Standard rate`** đứng đầu tỷ lệ tip (`23,84%`) dù chậm nhất (`10,59 mph`), trong khi các tuyến cao tốc sân bay (`JFK`, `Newark`) và ngoại ô (`Nassau/Westchester`) đạt vận tốc gấp **2–2,8 lần** (`21,3–29,3 mph`, doanh thu `$79–$109/chuyến`).

| Mã | Loại Visual Power BI | Nguồn | Trục & Giá trị (DAX) | OLAP & Tương tác |
| :---: | :--- | :---: | :--- | :--- |
| **KPI** | 4 New Card Visuals | `A5`, `A7` | `[Tip Rate Profile %]`, `[Avg Speed Profile mph]`, `[Credit Card Share %]` (`A7`), `[Avg Distance Profile]` & `[Avg Passengers Profile]` | Slicer **Biểu phí** lọc `4.2–4.4` (không lọc `4.1`) |
| **4.1** | **100% Stacked Area Chart** | **`A7`** | Trục X: `dim_month[year_month]` → Drill **`dim_zone[BoroughName]`**; Legend: `DimPaymentType`; Giá trị: `[Payment Trips]` | **Roll-up/Drill-down (`Tháng → Quận`)** · Sử dụng đúng bảng `A7` tách riêng |
| **4.2** | **Quadrant Bubble Scatter Plot** | `A5` | Details: `DimRateCode[RateCodeName]` (lọc bỏ ngoại lai `Group ride` 619 chuyến & `Unknown` 0,01% tip kèm ghi chú); X: `[Tip Rate Profile %]`; Y: `[Avg Speed Profile mph]`; Size: `[Trips Profile]` | Đường chia 4 góc phần tư (`Avg Tip` × `Avg Speed`) · **Cross-filter → `4.3, 4.4`** |
| **4.3** | **Hierarchy Treemap (3 cấp)** | `A5` | Group: **`DimPassengerGroup` → `DimRateCode` → `DimDistanceBand`**; Values: `[Trips Profile]`; Tooltip: `[Avg Revenue per Trip Profile]`, `[Avg Distance Profile]` | **Roll-up / Drill-down 3 cấp** thay thế hoàn toàn Matrix trùng lặp của v1.0 |
| **4.4** | **Clustered Horizontal Bar (Ranked)** | `A5` | Trục Y: `DimRateCode[RateCodeName]` (sort giảm theo vận tốc); Giá trị: `[Avg Speed Profile mph]`; Nhãn phụ: `([Avg Revenue per Trip Profile])` | Top 1 (`Nassau/Westchester`) tô Vàng, `JFK` tô Ô-liu, còn lại Xám |

---

### Trang 5 (`P5` — MỚI) — Giám sát Vận hành Pipeline ETL & Chất lượng Kho (`DataOps`)

![Trang 5 — Giám sát Vận hành Pipeline ETL và Chất lượng Kho](./dashboard_mockups/05_P5_Giam_Sat_Pipeline_ETL_DataOps.png)

- **Giá trị nổi bật khi trình bày đồ án & CV:** Chứng minh kho dữ liệu không phải một bản nạp tĩnh một lần mà là **hệ thống vận hành có khả năng quan sát (Observability)**, kiểm soát toàn vẹn 3 chiều (`Nguồn = Fact + Quarantine`), lưu vết `SHA-256` và đo lường trực tiếp hiệu quả tối ưu qua từng lần chạy Mage AI.
- **Tính khả thi 100%:** Toàn bộ dữ liệu đọc trực tiếp từ **5 bảng/view tầng `meta` đã có sẵn** trong `DW_DB` (`meta.v_pipeline_run_summary`, `meta.pipeline_step_run`, `meta.file_manifest`, `meta.etl_watermark`, `meta.dq_rule_config` — tổng dung lượng `< 1 MB`) kết hợp `mart.agg_trip_daily[trip_count_dq_issue]`.

| Mã | Loại Visual Power BI | Nguồn | Trục & Giá trị (DAX) | OLAP & Tương tác |
| :---: | :--- | :---: | :--- | :--- |
| **KPI** | 5 New Card Visuals | `meta.*` | `[Pipeline Pass Ratio]` (`3/3`), `[Published Files]` (`36/36`), `[Total Loaded Rows]` (`108,87M`), `[Latest Inc Duration Min]` (`42,3p`), `[Active DQ Rules]` (`26`) | Slicer: `pipeline_name`, `run_status`, `source_schema_version` |
| **5.1** | **Clustered Horizontal Bar (Block Comparison)** | `meta.pipeline_step_run` | Trục Y: `block_uuid` (6 block lõi); Legend: `run_id` (`mage_run_2` Xám vs `mage_run_3` Vàng; riêng `quality_audit_and_tests` tô Xanh lá nhấn giảm **5,4×** `16,2p → 3,0p`); Giá trị: `[Step Duration Min]` | Cho phép mở rộng sang toàn bộ `file_id` của `mage_run_1` |
| **5.2** | **Clustered Column (36-File Manifest Timeline)** | `meta.file_manifest` | Trục X: `file_id` (`2021-01..2023-12`); Giá trị: `fact_rows`; Màu theo đợt & schema (`Full v1` Xám, `Full v2` Xám ô-liu, `Incremental` Vàng) | Vạch chia mốc đổi tên cột `Airport_fee` (T02/2023) & mốc chuyển sang Incremental |
| **5.3** | **Area-Line Chart (DQ Health Trend)** | `A1` + `meta.dq_rule_config` | Trục X: `dim_month[year_month]` (Drill `Năm → Tháng`); Giá trị: `[DQ Issue Rate %]` | Liên kết trực tiếp chất lượng vận hành ETL với độ tin cậy số liệu BI |
| **5.4** | **Audit Table + Watermark Status Banner** | `meta.v_pipeline_run_summary` + `meta.etl_watermark` | Cột: `run_id`, đợt nạp, `run_status` (pill xanh), `success_steps`, `total_rows_out`, `total_quarantine_rows`, `[Run Duration Formatted]`, `finished_at`; Banner đáy hiển thị `LSET` và trạng thái `active_run_id` | Bấm chọn 1 `run_id` → **Filter** biểu đồ `5.1` để soi từng bước của phiên đó |

---

### Trang `D1` (Drill-through) — Hồ sơ Chi tiết Khu vực (`Zone Deep-Dive Profile`)

![Trang D1 — Hồ sơ Chi tiết Khu vực JFK Airport (Drill-through)](./dashboard_mockups/06_D1_Drill_Through_Chi_Tiet_Khu_Vuc.png)

- **Cách kích hoạt:** Chuột phải vào bất kỳ **Khu vực / Quận** nào trên Ma trận `2.3` (P2), Bản đồ `3.1` (P3) hoặc Top Tuyến `3.4` (P3) → chọn **Drill through → Chi tiết Khu vực (D1)** (bật `Keep all filters = ON`, kèm nút `← Quay lại` góc trên trái).
- **Minh họa thực tế với `JFK Airport` (`ZoneKey = 132`, Queens):** Khu vực phát sinh nhu cầu đón ròng cực lớn (`4,93M` đón vs `1,25M` trả → `Net Flow = -3,68M`), mang về `$333,5M` doanh thu thuần (~`13%` cả NYC) với giá trị bình quân **`$68,60/chuyến` (gấp `2,88×` trung bình toàn thành phố)**; nhịp 24h cho thấy lượt đón bùng nổ từ **14h–23h** theo lịch hạ cánh bay quốc tế.

| Mã | Loại Visual Power BI | Nguồn | Nội dung hiển thị |
| :---: | :--- | :---: | :--- |
| **D1.0** | 5 Zone KPI Cards | `A1`, `A3` | `[Pickups]`, `[Dropoffs]`, `[Net Flow]`, `[Revenue Net]`, `[Avg Revenue per Trip]` (+ mật độ `/km²` ở footer) |
| **D1.1** | **Area Trend Chart** | `A1` | `[Trips]` theo `dim_month[year_month]` (Drill `Năm → Tháng`) |
| **D1.2** | **Clustered Column (24h Pickup vs Dropoff)** | `A3` | Trục `dim_hour[hour_key]`; 2 chuỗi `[Pickups]` (Vàng) & `[Dropoffs]` (Xám) nhận diện bản chất vùng nguồn hay vùng đích |
| **D1.3** | **Ranked Horizontal Bar (Top 8 Điểm đến)** | `A6` | `dim_route[dropoff_zone_name]` lọc Top N động; hiển thị kèm `[Route Avg Speed]` & `[Route Avg Rev/Trip]` |
| **D1.4** | **Donut Chart (Thanh toán của Khu vực)** | **`A7`** | `[Payment Trips]` theo `DimPaymentType` (tô Vàng cho `Credit Card`, Xám cho `Cash`) |

---

## 5. Tổng Hợp Kỹ Thuật OLAP & Tính Năng Nâng Cao (Đáp Ứng Trọn 15% Điểm Nâng Cao)

| Kỹ thuật OLAP / Power BI | Vị trí triển khai cụ thể | Mục đích phân tích |
| :--- | :--- | :--- |
| **Roll-up / Drill-down** | `1.1` (`Năm→Quý→Tháng→Ngày`) · `2.3` (`Quận→Zone` & `Năm→Tháng`) · `3.2` (`Khung giờ→24h`) · `4.1` (`Tháng→Quận`) · `4.3` (`Nhóm khách→Biểu phí→Cự ly`) · `5.3` (`Năm→Tháng`) · `5.4→5.1` (`Run→Block`) | Chuyển đổi linh hoạt giữa góc nhìn chiến lược vĩ mô và tác nghiệp chi tiết |
| **Drill-through** | Gọi **`D1`** từ `2.3` (P2), `3.1` (P3), `3.4` (P3) theo `dim_zone[ZoneName]` (`Keep all filters`) | Chẩn đoán tức thì 360° bất kỳ trong 265 khu vực NYC mà không làm rối trang tổng |
| **Field Parameters** | `1.1` (`Chuyến \| Khách`) · `1.3` (`Doanh thu \| Chuyến`) · `3.3` (`Doanh thu giờ \| Chuyến giờ`) | Giảm số lượng biểu đồ dư thừa, tăng mật độ thông tin mà vẫn giữ trang thoáng |
| **Slicer Vai trò động** | `3.1` & `3.2`: Toggle `[Đón khách \| Trả khách]` qua bảng ngắt kết nối `role_selector` | Đổi toàn bộ bản đồ PostGIS & Heatmap 7×24h giữa chiều Đón và chiều Trả trong 1 cú click |
| **Bookmarks & Reset** | `2.1`: chuyển `MR03 (2022→2023)` ↔ `MR02 (T5 vs T6)`; nút `↺` Reset toàn bộ bộ lọc ở mọi trang | Đóng gói mạch kể chuyện phân tích nguyên nhân (Root-cause storytelling) |
| **Dynamic Top-N Parameter** | `3.4` & `D1.3`: Numeric Range Parameter `TopN_Parameter` (`5, 10, 15, 20`) | Người dùng tự điều chỉnh số tuyến hiển thị theo nhu cầu điều phối đội xe |
| **Report Tooltip Page `T1`** | Gắn lên `1.2`, `1.3`, `2.3`, `4.1` | Xem nhanh 6 chỉ số tháng (MoM, YoY, DQ) khi rê chuột không cần rời mắt khỏi đồ thị |
| **Conditional Highlight** | `1.1`, `1.3`, `2.3`, `3.2`, `3.4`, `4.4`, `5.1` | Tự động tô Vàng Top #1 / Xanh–Đỏ âm dương / thang nhiệt tuần tự |
| **Left Sidebar + Sync Slicers** | Thanh điều hướng trái đồng bộ Năm/Tháng (`P1–P4`), Quận (`P2–P3`) | Trải nghiệm mượt mà, nhất quán xuyên suốt như ứng dụng web |

---

## 6. Bộ Measure DAX Bổ Sung & Bản Vá `A7` (Sẵn Sàng Dán Vào Power BI Desktop)

Giữ nguyên toàn bộ `measures.dax` gốc của Bình cho `A1–A6`, đồng thời bổ sung/cập nhật nhóm measure mới dưới đây vào bảng `_Measures`:

```dax
// =============================================================================
// 1. VÁ ĐỒNG BỘ BẢNG A7 (agg_payment_monthly) — Cho Visual 4.1 & D1.4
// =============================================================================
MEASURE '_Measures'[Payment Trips] =
    SUM ( agg_payment_monthly[trip_count] )

MEASURE '_Measures'[Payment Share in Month %] =
    DIVIDE ( [Payment Trips], CALCULATE ( [Payment Trips], REMOVEFILTERS ( DimPaymentType ) ) )

MEASURE '_Measures'[Credit Card Share %] =
    DIVIDE (
        CALCULATE ( [Payment Trips], DimPaymentType[PaymentTypeName] = "Credit card" ),
        CALCULATE ( [Payment Trips], REMOVEFILTERS ( DimPaymentType ) )
    )

// =============================================================================
// 2. MÀU NHẤN TOP 1 / ĐỈNH (Pre-attentive Storytelling: Vàng #F5C518 vs Xám #C8C9CC)
// =============================================================================
MEASURE '_Measures'[Peak Month Bar Color] =
    VAR CurrentVal = [Trips]
    VAR MaxVal = MAXX ( ALLSELECTED ( dim_month[year_month] ), [Trips] )
    RETURN IF ( CurrentVal = MaxVal, "#F5C518", "#C8C9CC" )

MEASURE '_Measures'[Top 1 Route Color] =
    IF ( [Route Rank] = 1, "#F5C518", "#C8C9CC" )

// =============================================================================
// 3. DYNAMIC TOP-N ROUTE FILTER — Cho Visual 3.4 & D1.3 (Visual Filter = 1)
// =============================================================================
MEASURE '_Measures'[Route Avg Rev per Trip] =
    DIVIDE ( SUM ( agg_route_monthly[revenue_net] ), SUM ( agg_route_monthly[trip_count_amount_ok] ) )

MEASURE '_Measures'[Is In Top N Routes] =
    VAR N = SELECTEDVALUE ( TopN_Parameter[TopN], 10 )
    RETURN IF ( [Route Rank] <= N, 1, 0 )

// =============================================================================
// 4. WATERFALL PHÂN RÃ GIÁ CƯỚC MR03 (2022 -> 2023) & MR02 (T5 -> T6)
// Bảng nhập tay 'fare_driver_bridge'(Order, Component):
//   1:Fare | 2:Tip | 3:Extra | 4:MTA+Improvement | 5:Tolls+Airport | 6:Congestion+Other
// =============================================================================
MEASURE '_Measures'[MR03 Delta Per Trip 22_23] =
    VAR Comp = SELECTEDVALUE ( fare_driver_bridge[Component] )
    VAR V23 =
        SWITCH ( Comp,
            "Fare",            CALCULATE ( [Avg Fare per Trip], dim_month[year_number] = 2023 ),
            "Tip",             CALCULATE ( [Avg Tip per Trip], dim_month[year_number] = 2023 ),
            "Extra",           CALCULATE ( [Avg Extra per Trip], dim_month[year_number] = 2023 ),
            "MTA+Improvement", CALCULATE ( [Avg MTA+Improvement per Trip], dim_month[year_number] = 2023 ),
            "Tolls+Airport",   CALCULATE ( [Avg Tolls per Trip] + [Avg Airport per Trip], dim_month[year_number] = 2023 ),
            "Congestion",      CALCULATE ( [Avg Congestion per Trip], dim_month[year_number] = 2023 )
        )
    VAR V22 =
        SWITCH ( Comp,
            "Fare",            CALCULATE ( [Avg Fare per Trip], dim_month[year_number] = 2022 ),
            "Tip",             CALCULATE ( [Avg Tip per Trip], dim_month[year_number] = 2022 ),
            "Extra",           CALCULATE ( [Avg Extra per Trip], dim_month[year_number] = 2022 ),
            "MTA+Improvement", CALCULATE ( [Avg MTA+Improvement per Trip], dim_month[year_number] = 2022 ),
            "Tolls+Airport",   CALCULATE ( [Avg Tolls per Trip] + [Avg Airport per Trip], dim_month[year_number] = 2022 ),
            "Congestion",      CALCULATE ( [Avg Congestion per Trip], dim_month[year_number] = 2022 )
        )
    RETURN V23 - V22

MEASURE '_Measures'[May vs Jun Delta %] =
    VAR RevMay = CALCULATE ( [Revenue Net], dim_month[month_number] = 5 )
    VAR RevJun = CALCULATE ( [Revenue Net], dim_month[month_number] = 6 )
    RETURN DIVIDE ( RevJun - RevMay, RevMay )

// =============================================================================
// 5. PAGE 5 — GIÁM SÁT PIPELINE ETL & DATAOPS (Đọc trực tiếp từ schema meta)
// =============================================================================
MEASURE '_Measures'[ETL Total Runs] =
    COUNTROWS ( v_pipeline_run_summary )

MEASURE '_Measures'[ETL Success Runs] =
    CALCULATE ( COUNTROWS ( v_pipeline_run_summary ), v_pipeline_run_summary[run_status] = "SUCCESS" )

MEASURE '_Measures'[ETL Published Files] =
    CALCULATE ( COUNTROWS ( file_manifest ), file_manifest[load_status] = "PUBLISHED" )

MEASURE '_Measures'[ETL Total Fact Rows] =
    SUM ( file_manifest[fact_rows] )

MEASURE '_Measures'[ETL Total Quarantine] =
    SUM ( file_manifest[quarantine_rows] )

MEASURE '_Measures'[ETL Step Duration Min] =
    DIVIDE (
        SUMX (
            FILTER ( pipeline_step_run, ISBLANK ( pipeline_step_run[file_id] ) ),
            DATEDIFF ( pipeline_step_run[started_at], pipeline_step_run[finished_at], SECOND )
        ),
        60
    )

MEASURE '_Measures'[ETL Latest Inc Duration Min] =
    VAR LastRun =
        CALCULATE (
            MAX ( v_pipeline_run_summary[run_id] ),
            v_pipeline_run_summary[pipeline_name] = "master_etl_pipeline",
            v_pipeline_run_summary[run_status] = "SUCCESS"
        )
    RETURN
        DIVIDE (
            CALCULATE ( SUM ( v_pipeline_run_summary[total_duration_seconds] ), v_pipeline_run_summary[run_id] = LastRun ),
            60
        )

MEASURE '_Measures'[ETL Active DQ Rules] =
    CALCULATE ( COUNTROWS ( dq_rule_config ), dq_rule_config[is_active] = TRUE () )
```

---

## 7. Phân Công Triển Khai Cho Nhóm (Mỗi Thành Viên 2 Trang — Tối Ưu Theo Thế Mạnh)

| Thành viên | Trang phụ trách (2 trang / người) | Đầu việc triển khai cụ thể trên Power BI Desktop | Mốc kiểm tra hoàn tất |
| :--- | :--- | :--- | :--- |
| **Tú (TTU)** | **P1** (Trang đầu) + **P5** (Trang cuối) *(kèm Tooltip `T1`)* | Kết nối bổ sung 5 bảng `meta`, dựng khung **Sidebar trái** chuẩn, dựng **P1 (Tổng quan & Tăng trưởng + T1)** và **P5 (Giám sát Pipeline ETL & DataOps)**; ghép thành file `.pbix` tổng | Khớp `CB01`, `CB08`, `MR04`, Tooltip `T1` và số liệu thật 3 phiên `mage_run_1..3` |
| **Bình (NBINH)** | **P2** + **P4** *(2 trang giữa — Doanh thu & Hành vi)* | Dựng template `.pbit` chung (Import `mart A1–A7`, áp `powerbi_theme_nyc_yellow_taxi.json`, dán bộ `measures.dax` + bản vá `A7` & `MR03`); dựng **P2 (Doanh thu + Waterfall MR02/MR03)** và **P4 (Thanh toán `A7`, Scatter `MR01`, Treemap `CB05`)** | Khớp `CB02`, `CB03`, `CB05`, `MR01`, `MR02`, `MR03`, `MR05B` |
| **Tinh (STINH)** | **P3** + **D1** *(2 trang giữa — Không gian & Drill-through)* | Dựng **P3 (Bản đồ Azure Maps PostGIS + Heatmap 7×24h + Xu hướng giờ + Combo Top N Tuyến)** và **D1 (Drill-through Hồ sơ Chi tiết Khu vực)** kế thừa bộ lọc từ `P2`/`P3` | Kiểm tra toggle `[Đón \| Trả]`, Dynamic Top-N và Drill-through `P2/P3 → D1` kèm nút Quay lại |

**Quy trình phối hợp nhanh (không giẫm chân nhau):**
1. **Bước 1 (Bình):** Tạo file template chung `NYC_Yellow_Taxi_Template.pbit` (kết nối `mart A1–A7` + 5 Dim `dds` + 5 bảng `meta`, áp theme JSON, dán đủ DAX và tạo sẵn khung Sidebar trái) rồi gửi cho Tú và Tinh.
2. **Bước 2 (Song song cả 3 người):** Mở cùng file `.pbit` → **Tú** làm `P1 + T1 + P5`, **Bình** làm `P2 + P4`, **Tinh** làm `P3 + D1` (bám đúng bố cục & màu sắc trong `docs/dashboard_mockups/`).
3. **Bước 3 (Tú ghép tổng & rà soát):** Copy–paste các trang về chung 1 file `.pbix` duy nhất (vì dùng chung Semantic Model & Measure nên giữ nguyên 100% tương tác), kiểm tra Sync Slicers, Bookmarks và Drill-through `P2/P3 → D1`.
