"""Canonical, verified SQL query templates shared by offline fallback and DB verification."""
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class QuerySpec:
    query_id: str
    title: str
    sql: str
    description: str


def build_warehouse_overview_sql() -> QuerySpec:
    return QuerySpec(
        query_id="Q01_WAREHOUSE_TOTAL",
        title="Tổng quan toàn kho (36 tệp nguồn)",
        description="Tổng số bản ghi, doanh thu gộp/thuần và tỷ lệ sạch trên toàn bộ kho dữ liệu (gồm cả 924 dòng ngoài kỳ 2021-2023).",
        sql="""
SELECT
    SUM(a.trip_count)::bigint AS total_trips,
    ROUND(SUM(a.revenue_gross), 2) AS revenue_gross_usd,
    ROUND(SUM(a.revenue_net), 2) AS revenue_net_usd,
    SUM(a.trip_count_dq_issue)::bigint AS dq_issue_trips,
    ROUND((SUM(a.trip_count) - SUM(a.trip_count_dq_issue)) * 100.0 / NULLIF(SUM(a.trip_count), 0), 2) AS clean_rate_pct
FROM mart.agg_trip_daily a
        """.strip(),
    )


def build_period_overview_sql(year_start: int = 2021, year_end: int = 2023) -> QuerySpec:
    return QuerySpec(
        query_id="Q02_PERIOD_TOTAL",
        title=f"Tổng quan kỳ phân tích {year_start}–{year_end}",
        description=f"Tổng số chuyến, doanh thu gộp/thuần, cự ly/tốc độ trung bình và tỷ lệ sạch trong năm đón khách {year_start}–{year_end}.",
        sql=f"""
SELECT
    SUM(a.trip_count)::bigint AS total_trips,
    ROUND(SUM(a.revenue_gross), 2) AS revenue_gross_usd,
    ROUND(SUM(a.revenue_net), 2) AS revenue_net_usd,
    ROUND(SUM(a.revenue_net) / NULLIF(SUM(a.trip_count_amount_ok), 0), 2) AS avg_revenue_per_trip_usd,
    ROUND(SUM(a.distance_sum_dist_ok) / NULLIF(SUM(a.trip_count_dist_ok), 0), 2) AS avg_distance_miles,
    ROUND((SUM(a.distance_sum_td_ok) * 3600.0) / NULLIF(SUM(a.duration_sum_td_ok), 0), 2) AS avg_speed_mph,
    ROUND(SUM(a.tip_sum_tip_base) * 100.0 / NULLIF(SUM(a.fare_sum_tip_base), 0), 2) AS tip_rate_pct,
    ROUND((SUM(a.trip_count) - SUM(a.trip_count_dq_issue)) * 100.0 / NULLIF(SUM(a.trip_count), 0), 2) AS clean_rate_pct
FROM mart.agg_trip_daily a
JOIN mart.dim_date d ON d."DateKey" = a.pickup_date_key
WHERE d."YearNumber" BETWEEN {int(year_start)} AND {int(year_end)}
        """.strip(),
    )


def build_yearly_breakdown_sql() -> QuerySpec:
    return QuerySpec(
        query_id="Q03_BY_YEAR",
        title="Số chuyến & doanh thu theo từng năm (2021–2023)",
        description="So sánh quy mô chuyến, doanh thu thuần và doanh thu bình quân/chuyến theo năm đón khách.",
        sql="""
SELECT
    d."YearNumber" AS year_number,
    SUM(a.trip_count)::bigint AS total_trips,
    ROUND(SUM(a.revenue_net), 2) AS revenue_net_usd,
    ROUND(SUM(a.revenue_net) / NULLIF(SUM(a.trip_count_amount_ok), 0), 2) AS avg_revenue_per_trip_usd,
    ROUND((SUM(a.trip_count) - SUM(a.trip_count_dq_issue)) * 100.0 / NULLIF(SUM(a.trip_count), 0), 2) AS clean_rate_pct
FROM mart.agg_trip_daily a
JOIN mart.dim_date d ON d."DateKey" = a.pickup_date_key
WHERE d."YearNumber" BETWEEN 2021 AND 2023
GROUP BY d."YearNumber"
ORDER BY d."YearNumber"
        """.strip(),
    )


def build_month_compare_sql(year: int = 2023, m1: int = 5, m2: int = 6) -> QuerySpec:
    return QuerySpec(
        query_id="Q04_COMPARE_MONTHS",
        title=f"So sánh tháng {m1}/{year} và tháng {m2}/{year}",
        description=f"Phân rã số chuyến, doanh thu thuần, số ngày hoạt động và doanh thu bình quân/ngày giữa tháng {m1}/{year} và {m2}/{year}.",
        sql=f"""
SELECT
    d."YearMonth" AS year_month,
    COUNT(DISTINCT d."DateKey")::int AS active_days,
    SUM(a.trip_count)::bigint AS total_trips,
    ROUND(SUM(a.revenue_net), 2) AS revenue_net_usd,
    ROUND(SUM(a.revenue_net) / NULLIF(COUNT(DISTINCT d."DateKey"), 0), 2) AS avg_revenue_per_day_usd,
    ROUND(SUM(a.revenue_net) / NULLIF(SUM(a.trip_count_amount_ok), 0), 2) AS avg_revenue_per_trip_usd
FROM mart.agg_trip_daily a
JOIN mart.dim_date d ON d."DateKey" = a.pickup_date_key
WHERE d."YearNumber" = {int(year)} AND d."MonthNumber" IN ({int(m1)}, {int(m2)})
GROUP BY d."YearMonth", d."MonthNumber"
ORDER BY d."MonthNumber"
        """.strip(),
    )


def build_single_month_sql(year: int, month: int) -> QuerySpec:
    return QuerySpec(
        query_id="Q05_SINGLE_MONTH",
        title=f"Chi tiết tháng {month:02d}/{year}",
        description=f"Số chuyến, doanh thu thuần, doanh thu gộp và tỷ lệ dữ liệu sạch tháng {month:02d}/{year}.",
        sql=f"""
SELECT
    d."YearMonth" AS year_month,
    SUM(a.trip_count)::bigint AS total_trips,
    ROUND(SUM(a.revenue_gross), 2) AS revenue_gross_usd,
    ROUND(SUM(a.revenue_net), 2) AS revenue_net_usd,
    ROUND(SUM(a.revenue_net) / NULLIF(SUM(a.trip_count_amount_ok), 0), 2) AS avg_revenue_per_trip_usd,
    ROUND((SUM(a.trip_count) - SUM(a.trip_count_dq_issue)) * 100.0 / NULLIF(SUM(a.trip_count), 0), 2) AS clean_rate_pct
FROM mart.agg_trip_daily a
JOIN mart.dim_date d ON d."DateKey" = a.pickup_date_key
WHERE d."YearNumber" = {int(year)} AND d."MonthNumber" = {int(month)}
GROUP BY d."YearMonth"
        """.strip(),
    )


def build_top_boroughs_sql(year: int | None = None, limit: int = 10) -> QuerySpec:
    yr_filter = f'AND d."YearNumber" = {int(year)}' if year else 'AND d."YearNumber" BETWEEN 2021 AND 2023'
    label = f"năm {year}" if year else "2021–2023"
    return QuerySpec(
        query_id="Q06_TOP_BOROUGHS",
        title=f"Top quận theo lượt đón ({label})",
        description=f"Phân bố số chuyến và doanh thu thuần theo quận đón khách ({label}).",
        sql=f"""
SELECT
    z."BoroughName" AS borough_name,
    SUM(a.trip_count)::bigint AS total_trips,
    ROUND(SUM(a.revenue_net), 2) AS revenue_net_usd
FROM mart.agg_trip_daily a
JOIN mart.dim_date d ON d."DateKey" = a.pickup_date_key
JOIN mart.dim_zone z ON z."ZoneKey" = a.pickup_zone_key
WHERE 1=1 {yr_filter}
GROUP BY z."BoroughName"
ORDER BY total_trips DESC
LIMIT {int(limit)}
        """.strip(),
    )


def build_top_zones_sql(role: str = "PICKUP", year: int | None = None, limit: int = 5) -> QuerySpec:
    role_norm = "DROPOFF" if role.upper() == "DROPOFF" else "PICKUP"
    role_vn = "trả khách" if role_norm == "DROPOFF" else "đón khách"
    yr_filter = (
        f"AND a.month_key BETWEEN {int(year)}01 AND {int(year)}12"
        if year
        else "AND a.month_key BETWEEN 202101 AND 202312"
    )
    return QuerySpec(
        query_id="Q07_TOP_ZONES",
        title=f"Top {limit} khu vực {role_vn} đông nhất",
        description=f"Xếp hạng khu vực NYC theo số lượt {role_vn} từ mart.agg_zone_activity.",
        sql=f"""
SELECT
    z."ZoneName" AS zone_name,
    z."BoroughName" AS borough_name,
    SUM(a.trip_count)::bigint AS total_trips
FROM mart.agg_zone_activity a
JOIN mart.dim_zone z ON z."ZoneKey" = a.zone_key
WHERE a.role = '{role_norm}'
  AND z.is_nyc_zone = true
  {yr_filter}
GROUP BY z."ZoneName", z."BoroughName"
ORDER BY total_trips DESC
LIMIT {int(limit)}
        """.strip(),
    )


def build_top_routes_sql(year: int | None = None, limit: int = 5) -> QuerySpec:
    yr_filter = (
        f"AND a.month_key BETWEEN {int(year)}01 AND {int(year)}12"
        if year
        else "AND a.month_key BETWEEN 202101 AND 202312"
    )
    return QuerySpec(
        query_id="Q08_TOP_ROUTES",
        title=f"Top {limit} tuyến đón → trả phổ biến nhất",
        description="Xếp hạng tuyến đường theo số chuyến, kèm doanh thu thuần và tốc độ trung bình.",
        sql=f"""
SELECT
    r.route_label,
    SUM(a.trip_count)::bigint AS total_trips,
    ROUND(SUM(a.revenue_net), 2) AS revenue_net_usd,
    ROUND((SUM(a.distance_sum_td_ok) * 3600.0) / NULLIF(SUM(a.duration_sum_td_ok), 0), 2) AS avg_speed_mph
FROM mart.agg_route_monthly a
JOIN mart.dim_route r ON r.route_key = a.route_key
WHERE 1=1 {yr_filter}
GROUP BY r.route_label
ORDER BY total_trips DESC
LIMIT {int(limit)}
        """.strip(),
    )


def build_payment_mix_sql(year: int | None = None) -> QuerySpec:
    yr_filter = (
        f"AND a.month_key BETWEEN {int(year)}01 AND {int(year)}12"
        if year
        else "AND a.month_key BETWEEN 202101 AND 202312"
    )
    return QuerySpec(
        query_id="Q09_PAYMENT_MIX",
        title="Cơ cấu phương thức thanh toán",
        description="Số chuyến, doanh thu thuần và tỷ trọng (%) theo từng hình thức thanh toán.",
        sql=f"""
WITH base AS (
    SELECT
        p."PaymentTypeName" AS payment_type_name,
        SUM(a.trip_count)::bigint AS total_trips,
        ROUND(SUM(a.revenue_net), 2) AS revenue_net_usd
    FROM mart.agg_payment_monthly a
    JOIN dds."DimPaymentType" p ON p."PaymentTypeKey" = a.payment_type_key
    WHERE 1=1 {yr_filter}
    GROUP BY p."PaymentTypeName"
)
SELECT
    payment_type_name,
    total_trips,
    revenue_net_usd,
    ROUND(total_trips * 100.0 / NULLIF(SUM(total_trips) OVER (), 0), 2) AS share_pct
FROM base
ORDER BY total_trips DESC
        """.strip(),
    )


def build_tip_rate_sql(year: int | None = None) -> QuerySpec:
    yr_filter = f'AND d."YearNumber" = {int(year)}' if year else 'AND d."YearNumber" BETWEEN 2021 AND 2023'
    return QuerySpec(
        query_id="Q10_TIP_RATE",
        title="Tỷ lệ tip trung bình (thẻ tín dụng hợp lệ)",
        description="Tip rate chuẩn B03/MR01 trên các chuyến thanh toán điện tử, FareAmount > 0 và IsAmountUsable = true.",
        sql=f"""
SELECT
    SUM(a.trip_count_tip_base)::bigint AS eligible_trips,
    ROUND(SUM(a.tip_sum_tip_base), 2) AS total_tip_usd,
    ROUND(SUM(a.fare_sum_tip_base), 2) AS total_fare_usd,
    ROUND(SUM(a.tip_sum_tip_base) * 100.0 / NULLIF(SUM(a.fare_sum_tip_base), 0), 2) AS tip_rate_pct
FROM mart.agg_trip_daily a
JOIN mart.dim_date d ON d."DateKey" = a.pickup_date_key
WHERE 1=1 {yr_filter}
        """.strip(),
    )


def build_dq_summary_sql() -> QuerySpec:
    return QuerySpec(
        query_id="Q11_DQ_SUMMARY",
        title="Chất lượng dữ liệu (DQ) & tỷ lệ sạch toàn kho",
        description="Thống kê tổng số chuyến có gắn cờ bất thường nghiệp vụ và tỷ lệ dữ liệu sạch.",
        sql="""
SELECT
    SUM(a.trip_count)::bigint AS total_trips,
    SUM(a.trip_count_dq_issue)::bigint AS dq_issue_trips,
    (SUM(a.trip_count) - SUM(a.trip_count_dq_issue))::bigint AS clean_trips,
    ROUND(SUM(a.trip_count_dq_issue) * 100.0 / NULLIF(SUM(a.trip_count), 0), 2) AS dq_issue_rate_pct,
    ROUND((SUM(a.trip_count) - SUM(a.trip_count_dq_issue)) * 100.0 / NULLIF(SUM(a.trip_count), 0), 2) AS clean_rate_pct
FROM mart.agg_trip_daily a
        """.strip(),
    )


def build_etl_status_sql() -> QuerySpec:
    return QuerySpec(
        query_id="Q12_ETL_STATUS",
        title="Trạng thái nạp ETL & sổ tệp (meta.file_manifest)",
        description="Số lượng tệp theo trạng thái nạp, tổng số dòng nguồn, dòng vào Fact và dòng cách ly.",
        sql="""
SELECT
    load_status,
    COUNT(*)::int AS file_count,
    COALESCE(SUM(total_rows), 0)::bigint AS total_source_rows,
    COALESCE(SUM(fact_rows), 0)::bigint AS total_fact_rows,
    COALESCE(SUM(quarantine_rows), 0)::bigint AS total_quarantine_rows
FROM meta.file_manifest
GROUP BY load_status
ORDER BY file_count DESC
        """.strip(),
    )


def build_vendor_share_sql(year: int | None = None) -> QuerySpec:
    yr_filter = f'AND d."YearNumber" = {int(year)}' if year else 'AND d."YearNumber" BETWEEN 2021 AND 2023'
    return QuerySpec(
        query_id="Q13_VENDOR_SHARE",
        title="Thị phần các hãng taxi (Vendor)",
        description="Số chuyến, doanh thu thuần và tỷ trọng (%) theo từng hãng vận hành.",
        sql=f"""
WITH base AS (
    SELECT
        v."VendorName" AS vendor_name,
        SUM(a.trip_count)::bigint AS total_trips,
        ROUND(SUM(a.revenue_net), 2) AS revenue_net_usd
    FROM mart.agg_trip_daily a
    JOIN mart.dim_date d ON d."DateKey" = a.pickup_date_key
    JOIN dds."DimVendor" v ON v."VendorKey" = a.vendor_key
    WHERE 1=1 {yr_filter}
    GROUP BY v."VendorName"
)
SELECT
    vendor_name,
    total_trips,
    revenue_net_usd,
    ROUND(total_trips * 100.0 / NULLIF(SUM(total_trips) OVER (), 0), 2) AS share_pct
FROM base
ORDER BY total_trips DESC
        """.strip(),
    )


def build_revenue_components_sql(year: int | None = None) -> QuerySpec:
    yr_filter = f'AND d."YearNumber" = {int(year)}' if year else 'AND d."YearNumber" BETWEEN 2021 AND 2023'
    return QuerySpec(
        query_id="Q14_REV_COMPONENTS",
        title="Cơ cấu 8 thành phần doanh thu thuần",
        description="Tổng cước cơ bản, phụ phí, thuế MTA, phí sân bay, phí tắc nghẽn, cầu đường và tip.",
        sql=f"""
SELECT
    ROUND(SUM(a.fare_net), 2) AS fare_usd,
    ROUND(SUM(a.tip_net), 2) AS tip_usd,
    ROUND(SUM(a.tolls_net), 2) AS tolls_usd,
    ROUND(SUM(a.congestion_net), 2) AS congestion_usd,
    ROUND(SUM(a.extra_net), 2) AS extra_usd,
    ROUND(SUM(a.airport_net), 2) AS airport_usd,
    ROUND(SUM(a.mta_tax_net), 2) AS mta_tax_usd,
    ROUND(SUM(a.improvement_net), 2) AS improvement_usd,
    ROUND(SUM(a.revenue_net), 2) AS total_revenue_net_usd
FROM mart.agg_trip_daily a
JOIN mart.dim_date d ON d."DateKey" = a.pickup_date_key
WHERE 1=1 {yr_filter}
        """.strip(),
    )


EXAMPLE_QUESTIONS: list[dict[str, str]] = [
    {"label": "Tổng quan toàn kho", "question": "Tổng số chuyến và doanh thu toàn kho (36 tệp) là bao nhiêu?"},
    {"label": "Kỳ 2021–2023", "question": "Tổng số chuyến và doanh thu thuần giai đoạn 2021-2023?"},
    {"label": "So sánh tháng 5–6/2023", "question": "So sánh doanh thu tháng 5/2023 và tháng 6/2023?"},
    {"label": "Top 5 khu vực đón", "question": "Top 5 khu vực đón khách đông nhất?"},
    {"label": "Top 5 tuyến đường", "question": "Top 5 tuyến đón trả phổ biến nhất?"},
    {"label": "Thanh toán & thẻ", "question": "Cơ cấu hình thức thanh toán và tỷ trọng thẻ tín dụng?"},
    {"label": "Tỷ lệ tip", "question": "Tỷ lệ tip trung bình trên chuyến thẻ tín dụng là bao nhiêu?"},
    {"label": "Trạng thái ETL", "question": "Trạng thái nạp ETL hiện có bao nhiêu tệp PUBLISHED?"},
]
