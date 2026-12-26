"""Số chuyến vi phạm theo rule, tính từ dds.FactTaxiTrip và lưu vào meta.dq_stats_snapshot.

Quét bảng Fact (khoảng 108 triệu dòng) hai lần, mất vài phút, nên không chạy mỗi lần mở trang:
người dùng bấm "Tính lại số liệu" thì chạy nền một lần, trang đọc bản tính gần nhất.
Lần quét thứ hai đếm số chuyến vượt từng mức ngưỡng (dq_levels) để xem trước khi đổi ngưỡng.
"""
from datetime import datetime
import json
import threading

from psycopg2.extras import RealDictCursor

from app.db import get_meta_write_connection, get_readonly_connection
from app.services.dq_levels import levels_from_rows, levels_sql

COMBO_SQL = """
    SELECT substring(m.file_name from 'yellow_tripdata_([0-9]{4})')::int AS file_year,
           coalesce(f."DataQualityFlags", '') AS data_flags,
           coalesce(f."AttributeQualityFlags", '') AS attr_flags,
           count(*) AS n
    FROM dds."FactTaxiTrip" f
    JOIN meta.file_manifest m ON m.file_id = f."SourceFileID"
    GROUP BY 1, 2, 3
"""
KEEP_SNAPSHOTS = 5

_state = {"running": False, "started_at": None, "finished_at": None, "error": None}
_lock = threading.Lock()


def schema_ready() -> bool:
    with get_readonly_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT to_regclass('meta.rule_change_log') IS NOT NULL "
                    "AND to_regclass('meta.dq_stats_snapshot') IS NOT NULL")
        return bool(cur.fetchone()[0])


def _refresh() -> None:
    try:
        with get_readonly_connection(timeout_ms=900_000) as conn, conn.cursor() as cur:
            cur.execute("SET max_parallel_workers_per_gather = 4")
            cur.execute(COMBO_SQL)
            combos = [[y, d, a, int(n)] for y, d, a, n in cur.fetchall()]
            cur.execute(levels_sql())
            cols = [c[0] for c in cur.description]
            levels = levels_from_rows([dict(zip(cols, r)) for r in cur.fetchall()])
        total = sum(c[3] for c in combos)
        with get_meta_write_connection() as conn, conn.cursor() as cur:
            cur.execute("INSERT INTO meta.dq_stats_snapshot (fact_rows, combos, levels) "
                        "VALUES (%s, %s::jsonb, %s::jsonb)", (total, json.dumps(combos), json.dumps(levels)))
            cur.execute("""DELETE FROM meta.dq_stats_snapshot WHERE snapshot_id NOT IN
                           (SELECT snapshot_id FROM meta.dq_stats_snapshot
                            ORDER BY snapshot_id DESC LIMIT %s)""", (KEEP_SNAPSHOTS,))
        _state["error"] = None
    except Exception as exc:  # hiện lỗi trên trang thay vì làm chết luồng nền
        _state["error"] = str(exc)
    finally:
        _state["running"] = False
        _state["finished_at"] = datetime.now().isoformat(timespec="seconds")


def start_refresh() -> dict:
    with _lock:
        if not _state["running"]:
            _state.update(running=True, started_at=datetime.now().isoformat(timespec="seconds"), error=None)
            threading.Thread(target=_refresh, daemon=True).start()
    return refresh_status()


def refresh_status() -> dict:
    return dict(_state)


def _codes(text: str) -> list[str]:
    return [c for c in text.split(";") if c]


def summarize(group_of: dict[str, str]) -> dict | None:
    """group_of: {rule_code: rule_group}. Trả None khi chưa có bản tính nào."""
    with get_readonly_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT computed_at, fact_rows, combos, levels FROM meta.dq_stats_snapshot "
                    "ORDER BY snapshot_id DESC LIMIT 1")
        snap = cur.fetchone()
    if not snap:
        return None
    years = sorted({c[0] for c in snap["combos"]})
    yi = {y: i for i, y in enumerate(years)}
    zero = lambda: [0] * len(years)  # noqa: E731
    rows, bad_any, attr_warn = zero(), zero(), zero()
    bad = {g: zero() for g in ("time", "distance", "amount")}
    rule = {code: {"flagged": zero(), "only_all": 0, "only_group": 0} for code in group_of}
    for y, data_flags, attr_flags, n in snap["combos"]:
        i = yi[y]
        rows[i] += n
        data, attr = _codes(data_flags), _codes(attr_flags)
        if data:
            bad_any[i] += n
        if attr:
            attr_warn[i] += n
        groups = {}
        for c in data:
            groups.setdefault(group_of.get(c, "?"), []).append(c)
        for g in groups:
            if g in bad:
                bad[g][i] += n
        for c in data + attr:
            if c not in rule:
                continue
            rule[c]["flagged"][i] += n
            if c in attr:
                if len(attr) == 1:
                    rule[c]["only_all"] += n
                    rule[c]["only_group"] += n
            else:
                if len(data) == 1:
                    rule[c]["only_all"] += n
                if len(groups.get(group_of[c], [])) == 1:
                    rule[c]["only_group"] += n
    return {
        "computed_at": snap["computed_at"].isoformat(timespec="minutes"),
        "fact_rows": snap["fact_rows"],
        "years": years,
        "rows": rows,
        "bad_any": bad_any,
        "bad": bad,
        "attr_warn": attr_warn,
        "rules": rule,
        "levels": snap["levels"],  # None với bản tính cũ (trước khi có phần mức ngưỡng)
    }
