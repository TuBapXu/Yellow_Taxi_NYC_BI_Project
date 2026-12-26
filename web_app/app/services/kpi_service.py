"""KPI động: định nghĩa trong meta.kpi_definition, giá trị tính từ mart.agg_trip_daily.

DB lưu tỷ lệ ở thang 0..1 (comment của cột formula). Trang hiện % nên ngưỡng nhập ở thang %,
service đổi về 0..1 trước khi ghi với KPI có unit = '%'.
"""
import json

from psycopg2.extras import RealDictCursor

from app.db import get_meta_write_connection, get_readonly_connection
from app.services.rule_catalog import KPI_OPS
from app.services.rule_service import RuleError

# Các năm có file đã nạp xong (theo tên file), không ghi cứng: nạp thêm năm mới thì tự có thêm cột năm.
FILE_YEARS_SQL = """
    SELECT DISTINCT substring(file_name from 'yellow_tripdata_([0-9]{4})')::int AS y
    FROM meta.file_manifest WHERE load_status = 'PUBLISHED' ORDER BY 1
"""
SUMS_SQL = """
    SELECT pickup_date_key / 10000 AS y,
           sum(trip_count) AS n, sum(revenue_gross) AS gross, sum(revenue_net) AS rev,
           sum(trip_count_amount_ok) AS na, sum(fare_net) AS fare,
           sum(trip_count_dist_ok) AS nd, sum(distance_sum_dist_ok) AS dist,
           sum(trip_count_time_ok) AS nt, sum(duration_sum_time_ok) AS dur,
           sum(distance_sum_td_ok) AS dtd, sum(duration_sum_td_ok) AS utd,
           sum(passenger_sum_valid) AS pax, sum(trip_count_passenger_valid) AS npax,
           sum(tip_sum_tip_base) AS tip, sum(fare_sum_tip_base) AS tfare,
           sum(trip_count_dq_issue) AS bad, sum(trip_count_tip_base) AS ntip,
           sum(tip_net) AS tipn, sum(tolls_net) AS tolls, sum(extra_net) AS extra, sum(mta_tax_net) AS mta,
           sum(improvement_net) AS impr, sum(congestion_net) AS cong, sum(airport_net) AS airp
    FROM mart.agg_trip_daily
    GROUP BY 1
"""


def _div(a, b):
    return float(a) / float(b) if b else None


# Cùng công thức với meta.kpi_definition, viết lại trên cột của mart A1 (khớp dashboard).
KPI_FROM_MART = {
    "TRIPS_GROSS": lambda s: float(s["n"]),
    "REVENUE_GROSS": lambda s: float(s["gross"]),
    "REVENUE_USABLE": lambda s: float(s["rev"]),
    "AVG_FARE": lambda s: _div(s["fare"], s["na"]),
    "AVG_DISTANCE": lambda s: _div(s["dist"], s["nd"]),
    "AVG_DURATION": lambda s: _div(s["dur"], s["nt"]) / 60 if s["nt"] else None,
    "AVG_SPEED": lambda s: _div(s["dtd"] * 3600, s["utd"]),
    "AVG_PASSENGERS": lambda s: _div(s["pax"], s["npax"]),
    "TIP_RATE": lambda s: _div(s["tip"], s["tfare"]),
    "DQ_ISSUE_RATE": lambda s: _div(s["bad"], s["n"]),
}
def _scaled(f, sums, scale):
    val = f(sums) if f and sums else None
    return val * scale if val is not None else None


LATEST_SQL = """
    SELECT DISTINCT ON (kpi_code) kpi_code, kpi_version, kpi_name, formula, filter_spec, unit,
           warning_operator, warning_value, is_active
    FROM meta.kpi_definition ORDER BY kpi_code, kpi_version DESC
"""


def load_sums() -> dict:
    """Các tổng của mart A1 theo năm và toàn kho (chỉ đọc). Hộp "Tạo KPI" dùng để xem trước giá trị."""
    with get_readonly_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(SUMS_SQL)
        by_year = {int(r["y"]): {k: float(v or 0) for k, v in r.items() if k != "y"} for r in cur.fetchall()}
        cur.execute(FILE_YEARS_SQL)
        file_years = [r["y"] for r in cur.fetchall() if r["y"]]
    total = {k: sum(s[k] for s in by_year.values()) for k in next(iter(by_year.values()), {})}
    # Chuyến có ngày đón ngoài các năm của file (dữ liệu gốc TLC): chỉ nằm trong số toàn kho.
    outside = total.get("n", 0) - sum(by_year[y]["n"] for y in file_years if y in by_year)
    return {"all": total, "years": {y: by_year.get(y) for y in file_years}, "outside_trips": outside}


def load_kpi_state(sums: dict | None = None) -> list[dict]:
    with get_readonly_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(LATEST_SQL)
        defs = [dict(r) for r in cur.fetchall()]
    sums = sums or load_sums()
    by_year, total = sums["years"], sums["all"]
    out = []
    for d in defs:
        f = KPI_FROM_MART.get(d["kpi_code"])
        scale = 100 if d["unit"] == "%" else 1
        out.append({
            "code": d["kpi_code"], "version": d["kpi_version"], "name": d["kpi_name"], "formula": d["formula"],
            "filter": d["filter_spec"], "unit": d["unit"], "on": d["is_active"], "scale": scale,
            "op": d["warning_operator"],
            "thr": float(d["warning_value"]) * scale if d["warning_value"] is not None else None,
            "value": _scaled(f, total, scale),
            "years": {y: _scaled(f, by_year.get(y), scale) for y in by_year},
        })
    return out


def save_kpis(changes: list[dict], reason: str, changed_by: str) -> dict:
    """changes: [{code, on, op, thr}] với thr ở thang hiển thị (% cho KPI unit '%')."""
    reason, changed_by = (reason or "").strip(), (changed_by or "").strip()
    if len(reason) < 5:
        raise RuleError("Lý do thay đổi cần ít nhất 5 ký tự.")
    if not changed_by:
        raise RuleError("Cần nhập người đổi.")
    if not changes:
        raise RuleError("Không có thay đổi KPI nào.")
    done = []
    with get_meta_write_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT 1 FROM meta.kpi_definition FOR UPDATE")  # DISTINCT ON không đi cùng FOR UPDATE được
        cur.execute(LATEST_SQL)
        current = {r["kpi_code"]: dict(r) for r in cur.fetchall()}
        for c in changes:
            code = c.get("code")
            if code not in current:
                raise RuleError(f"Không có KPI {code}.")
            row = current[code]
            op, thr = c.get("op") or None, c.get("thr")
            if (op is None) != (thr is None):
                raise RuleError(f"{code}: cần nhập cả điều kiện và ngưỡng, hoặc bỏ cả hai.")
            if op is not None and op not in KPI_OPS:
                raise RuleError(f"{code}: điều kiện {op} không hợp lệ.")
            if thr is not None and (isinstance(thr, bool) or not isinstance(thr, (int, float))):
                raise RuleError(f"{code}: ngưỡng phải là số.")
            value = thr / 100 if thr is not None and row["unit"] == "%" else thr
            on = bool(c.get("on", row["is_active"]))
            old = {"on": row["is_active"], "op": row["warning_operator"],
                   "value": float(row["warning_value"]) if row["warning_value"] is not None else None}
            new = {"on": on, "op": op, "value": value}
            if old == new:
                continue
            cur.execute("""UPDATE meta.kpi_definition SET is_active = %s, warning_operator = %s, warning_value = %s
                           WHERE kpi_code = %s AND kpi_version = %s""", (on, op, value, code, row["kpi_version"]))
            cur.execute("""INSERT INTO meta.rule_change_log
                           (changed_by, object_type, object_code, version_from, version_to,
                            old_value, new_value, reason)
                           VALUES (%s, 'kpi', %s, %s, %s, %s::jsonb, %s::jsonb, %s)""",
                        (changed_by, code, row["kpi_version"], row["kpi_version"],
                         json.dumps(old), json.dumps(new), reason))
            done.append(code)
    if not done:
        raise RuleError("Không có thay đổi KPI nào so với DB.")
    return {"changed": done}


def load_log(limit: int = 100) -> list[dict]:
    with get_readonly_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("""SELECT log_id, changed_at, changed_by, object_type, object_code, version_from, version_to,
                              effective_from, old_value, new_value, reason
                       FROM meta.rule_change_log ORDER BY log_id DESC LIMIT %s""", (limit,))
        rows = cur.fetchall()
    return [{**r, "changed_at": r["changed_at"].isoformat(timespec="seconds"),
             "effective_from": r["effective_from"].strftime("%Y-%m") if r["effective_from"] else None} for r in rows]
