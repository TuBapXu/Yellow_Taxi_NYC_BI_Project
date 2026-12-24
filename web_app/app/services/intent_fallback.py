"""Deterministic offline NL -> SQL fallback engine (Vietnamese & English)."""
import re

from app.services import sql_catalog as cat


def _extract_year_range(text: str) -> tuple[int, int] | None:
    match = re.search(r"\b(202[1-3])\s*(?:[-–—]|đ[eế]n|to)\s*(202[1-3])\b", text, re.IGNORECASE)
    if match:
        y1, y2 = int(match.group(1)), int(match.group(2))
        return (min(y1, y2), max(y1, y2))
    return None


def _extract_year(text: str) -> int | None:
    if _extract_year_range(text):
        return None
    match = re.search(r"\b(202[1-3])\b", text)
    return int(match.group(1)) if match else None


def _extract_top_n(text: str, default: int = 5) -> int:
    match = re.search(r"\btop\s*(\d{1,2})\b", text, re.IGNORECASE)
    if match:
        return max(1, min(int(match.group(1)), 20))
    return default


def _extract_month_pair(text: str) -> tuple[int, int, int] | None:
    # Match e.g. "tháng 5/2023 và tháng 6/2023" or "tháng 5 và 6 năm 2023"
    m = re.search(
        r"th[aá]ng\s*(\d{1,2})\s*(?:/\s*(202[1-3]))?.*?(?:v[aà]|vs|so\s*v[oớ]i|-)\s*(?:th[aá]ng\s*)?(\d{1,2})\s*(?:/\s*(202[1-3])|n[aă]m\s*(202[1-3]))?",
        text,
        re.IGNORECASE,
    )
    if not m:
        return None
    m1 = int(m.group(1))
    m2 = int(m.group(3))
    yr = int(m.group(2) or m.group(4) or m.group(5) or _extract_year(text) or 2023)
    if 1 <= m1 <= 12 and 1 <= m2 <= 12 and m1 != m2:
        return (yr, m1, m2)
    return None


def _extract_single_month(text: str) -> tuple[int, int] | None:
    m1 = re.search(r"th[aá]ng\s*(\d{1,2})\s*(?:/|n[aă]m\s*)(202[1-3])", text, re.IGNORECASE)
    if m1:
        month, year = int(m1.group(1)), int(m1.group(2))
        if 1 <= month <= 12:
            return (year, month)
    m2 = re.search(r"\b(202[1-3])[-/](0?[1-9]|1[0-2])\b", text)
    if m2:
        return (int(m2.group(1)), int(m2.group(2)))
    return None


def match_fallback_query(question: str) -> cat.QuerySpec:
    """Map a natural-language BI question to a verified, read-only SQL query."""
    q = (question or "").strip().lower()
    year = _extract_year(q)
    top_n = _extract_top_n(q, default=5)

    # 1. ETL / Pipeline / File manifest
    if any(k in q for k in ("etl", "pipeline", "published", "tệp", "file", "manifest", "trạng thái nạp", "đợt nạp")):
        if not any(k in q for k in ("toàn kho", "doanh thu", "36 tệp")):
            return cat.build_etl_status_sql()
        if "published" in q or "trạng thái" in q or "etl" in q or "nạp" in q:
            return cat.build_etl_status_sql()

    # 2. Month-to-month comparison (e.g., May vs June 2023)
    pair = _extract_month_pair(q)
    if pair:
        return cat.build_month_compare_sql(pair[0], pair[1], pair[2])

    # 3. Single specific month (e.g., March 2022)
    single = _extract_single_month(q)
    if single:
        return cat.build_single_month_sql(single[0], single[1])

    # 4. Data quality / clean rate
    if any(k in q for k in ("chất lượng", "dữ liệu sạch", "tỷ lệ sạch", "dq", "cờ lỗi", "bất thường", "quarantine")):
        return cat.build_dq_summary_sql()

    # 5. Tip rate
    if any(k in q for k in ("tip", "tiền bo")):
        return cat.build_tip_rate_sql(year=year)

    # 6. Payment mix / credit card share
    if any(k in q for k in ("thanh toán", "payment", "thẻ", "credit", "tiền mặt", "cash")):
        return cat.build_payment_mix_sql(year=year)

    # 7. Revenue components breakdown
    if any(k in q for k in ("thành phần", "cơ cấu doanh thu", "phụ phí", "sân bay", "mta", "tắc nghẽn", "cầu đường", "tolls")):
        return cat.build_revenue_components_sql(year=year)

    # 8. Vendor share
    if any(k in q for k in ("hãng", "vendor", "cmt", "verifone", "curb")):
        return cat.build_vendor_share_sql(year=year)

    # 9. Top routes
    if any(k in q for k in ("tuyến", "route", "đón trả", "điểm đến")):
        return cat.build_top_routes_sql(year=year, limit=top_n)

    # 10. Top boroughs
    if any(k in q for k in ("quận", "borough", "manhattan", "queens", "brooklyn", "bronx")):
        return cat.build_top_boroughs_sql(year=year, limit=top_n)

    # 11. Top zones (pickup or dropoff)
    if any(k in q for k in ("khu vực", "zone", "điểm đón", "điểm trả", "đông nhất", "jfk", "laguardia")):
        role = "DROPOFF" if ("trả" in q or "dropoff" in q) and "đón" not in q else "PICKUP"
        return cat.build_top_zones_sql(role=role, year=year, limit=top_n)

    # 12. Yearly breakdown
    if any(k in q for k in ("từng năm", "theo năm", "mỗi năm", "so sánh năm", "yearly")):
        return cat.build_yearly_breakdown_sql()

    # 13. Full warehouse total (explicitly mentions 36 files / toàn kho / 108)
    if any(k in q for k in ("toàn kho", "36 tệp", "36 file", "tất cả dữ liệu", "tất cả năm", "warehouse")):
        return cat.build_warehouse_overview_sql()

    # 14. Specific year summary
    if year and any(k in q for k in ("chuyến", "doanh thu", "tổng", "revenue", "trip")):
        return cat.build_period_overview_sql(year, year)

    # Default: 2021-2023 dashboard period overview
    return cat.build_period_overview_sql(2021, 2023)
