"""Read and publish DQ rule versions in meta.dq_rule_config.

Quy ước (khớp dbt test assert_dq_rule_config_ready):
- Mỗi tháng file có đúng 1 dòng cho mỗi rule (bật hoặc tắt), cả bộ cùng một phiên bản.
- "Phiên bản mở" là các dòng effective_to IS NULL. Đổi rule = đóng phiên bản mở ở tháng áp dụng
  và chèn đủ dòng của mọi rule cho phiên bản mới. Nếu phiên bản mở chưa có file nào dùng và chọn đúng tháng
  của nó thì sửa thẳng phiên bản đó (không tạo phiên bản mới).
- Chỉ áp dụng cho tháng sau file mới nhất đã đăng ký trong meta.file_manifest: kho đã nạp không đổi.
"""
from datetime import date
import json
import re

import psycopg2
from psycopg2.extras import RealDictCursor

from app.db import get_meta_write_connection, get_readonly_connection
from app.services.rule_catalog import EDITABLE_PARAMS, LOCKED_RULES

LAST_MONTH_SQL = """
    SELECT max(to_date(substring(file_name from 'yellow_tripdata_([0-9]{4}-[0-9]{2})'), 'YYYY-MM'))
    FROM meta.file_manifest
"""
CONFIG_SQL = """
    SELECT rule_code, rule_group, rule_version, effective_from, effective_to, is_active, params, description
    FROM meta.dq_rule_config
    ORDER BY effective_from, rule_group, rule_code
"""


class RuleError(ValueError):
    """Thay đổi không hợp lệ; thông điệp hiển thị thẳng cho người dùng."""


def _month(d: date | None) -> str | None:
    return d.strftime("%Y-%m") if d else None


def _last_month(effective_to: date | None) -> str | None:
    """effective_to là mốc loại trừ; trang hiện tháng cuối cùng còn áp dụng."""
    return _month(_add_months(effective_to, -1)) if effective_to else None


def _parse_month(text: str) -> date:
    m = re.fullmatch(r"(\d{4})-(\d{2})", (text or "").strip())
    if not m or not 1 <= int(m.group(2)) <= 12:
        raise RuleError("Tháng áp dụng phải có dạng YYYY-MM.")
    return date(int(m.group(1)), int(m.group(2)), 1)


def _add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    return date(d.year + y, m + 1, 1)


def _config_by_version(rows: list[dict]) -> dict[str, dict]:
    """{phiên bản: {rule_code: (bật, tham số)}}; nếu một rule có nhiều dòng trong phiên bản thì lấy dòng mới nhất."""
    out: dict[str, dict] = {}
    for r in sorted(rows, key=lambda x: x["effective_from"]):
        out.setdefault(r["rule_version"], {})[r["rule_code"]] = (r["is_active"], r["params"])
    return out


def _versions(rows: list[dict], last: date | None, cfg: dict[str, dict]) -> list[dict]:
    out: dict[str, dict] = {}
    for r in rows:
        v = out.setdefault(r["rule_version"], {"version": r["rule_version"], "from": r["effective_from"],
                                               "to": r["effective_to"], "off": [], "rows": 0})
        v["from"] = min(v["from"], r["effective_from"])
        v["to"] = None if r["effective_to"] is None or v["to"] is None else max(v["to"], r["effective_to"])
        v["rows"] += 1
        if not r["is_active"]:
            v["off"].append(r["rule_code"])
    res, prev = [], None
    for v in sorted(out.values(), key=lambda x: x["from"]):
        used = bool(last and v["from"] <= last)
        now = cfg[v["version"]]
        changed = sorted(c for c in now if prev is not None and prev.get(c) != now[c])
        res.append({**v, "used": used, "from": _month(v["from"]), "to": _last_month(v["to"]),
                    "changed": changed, "first": prev is None})
        prev = now
    return res


def _since(code: str, versions: list[dict], cfg: dict[str, dict]) -> str | None:
    """Tháng đầu tiên mà cấu hình hiện tại của rule bắt đầu dùng (gộp các phiên bản liên tiếp giống nhau)."""
    if not versions:
        return None
    current, since = cfg[versions[-1]["version"]].get(code), versions[-1]["from"]
    for v in reversed(versions[:-1]):
        if cfg[v["version"]].get(code) != current:
            break
        since = v["from"]
    return since


def _open_rows(rows: list[dict]) -> list[dict]:
    return [r for r in rows if r["effective_to"] is None]


def load_rule_state() -> dict:
    with get_readonly_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(CONFIG_SQL)
        rows = [dict(r) for r in cur.fetchall()]
        cur.execute(LAST_MONTH_SQL)
        last = cur.fetchone()["max"]
    open_rows = _open_rows(rows)
    open_from = min((r["effective_from"] for r in open_rows), default=None)
    candidates = [d for d in (_add_months(last, 1) if last else None, open_from) if d]
    first_allowed = max(candidates) if candidates else None
    cfg = _config_by_version(rows)
    versions = _versions(rows, last, cfg)
    open_used = bool(last and open_from and open_from <= last)
    waiting = set(versions[-1]["changed"]) if versions and not open_used else set()
    rules = [{
        "code": r["rule_code"], "group": r["rule_group"], "desc": r["description"], "on": r["is_active"],
        "params": r["params"], "version": r["rule_version"], "from": _month(r["effective_from"]),
        "since": _since(r["rule_code"], versions, cfg),
        "waiting": r["rule_code"] in waiting,  # đổi ở phiên bản mở nhưng chưa có file nào dùng
        "lock": LOCKED_RULES.get(r["rule_code"]),
        "editable": [k for k in EDITABLE_PARAMS if k in r["params"]],  # "Từ" trước "Đến"
    } for r in open_rows]
    history: dict[str, list] = {}
    for r in rows:
        history.setdefault(r["rule_code"], []).append({
            "version": r["rule_version"], "from": _month(r["effective_from"]), "to": _last_month(r["effective_to"]),
            "on": r["is_active"], "params": r["params"]})
    return {
        "rules": rules,
        "history": history,
        "versions": versions,
        "open_version": open_rows[0]["rule_version"] if open_rows else None,
        "open_from": _month(open_from),
        "open_used": open_used,
        "last_loaded_month": _month(last),
        "next_month": _month(first_allowed),  # tháng của lần nạp tiếp theo: rule mới áp dụng từ đây
    }


def _bump(version: str, taken: set[str]) -> str:
    m = re.fullmatch(r"v(\d+)\.(\d+)", version or "")
    major, minor = (int(m.group(1)), int(m.group(2))) if m else (1, 0)
    while True:
        minor += 1
        cand = f"v{major}.{minor}"
        if cand not in taken:
            return cand


def _clean_params(code: str, old: dict, new: dict | None) -> dict:
    """Giữ nguyên các khóa cũ; chỉ cho đổi giá trị số của EDITABLE_PARAMS."""
    out = dict(old)
    for k, v in (new or {}).items():
        if k not in old:
            raise RuleError(f"{code}: không có tham số {k}.")
        if k not in EDITABLE_PARAMS:
            if v != old[k]:
                raise RuleError(f"{code}: tham số {k} không sửa trên web được.")
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise RuleError(f"{code}: {k} phải là số.")
        if EDITABLE_PARAMS[k][2]:
            if float(v) != int(v):
                raise RuleError(f"{code}: {k} phải là số nguyên.")
            v = int(v)
        out[k] = v
    return out


def _check_integrity(cur, eff: date) -> None:
    cur.execute("""
        SELECT count(DISTINCT rule_code) AS n_rules, count(*) AS n_rows, count(DISTINCT rule_version) AS n_versions,
               bool_or(rule_code = 'DATE_OUT_OF_DOMAIN' AND is_active) AS date_on
        FROM meta.dq_rule_config WHERE daterange(effective_from, effective_to, '[)') @> %s::date
    """, (eff,))
    row = cur.fetchone()  # RealDictCursor: đọc theo tên cột
    if not (row["n_rules"] == row["n_rows"] and row["n_versions"] == 1 and row["date_on"]):
        raise RuleError("Cấu hình sau khi lưu không hợp lệ (trùng dòng, lệch phiên bản "
                        "hoặc tắt rule bắt buộc). Đã hủy.")


def publish(target: dict[str, dict], effective_month: str | None, reason: str, changed_by: str) -> dict:
    """target: {rule_code: {"on": bool, "params": {...}}} cho các rule muốn đổi (rule khác giữ nguyên).
    effective_month None: áp dụng từ lần nạp tiếp theo (tháng ngay sau file mới nhất đã đăng ký)."""
    reason, changed_by = (reason or "").strip(), (changed_by or "").strip()
    if len(reason) < 5:
        raise RuleError("Lý do thay đổi cần ít nhất 5 ký tự.")
    if not changed_by:
        raise RuleError("Cần nhập người đổi.")
    eff = _parse_month(effective_month) if effective_month else None
    try:
        with get_meta_write_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("LOCK TABLE meta.dq_rule_config IN SHARE ROW EXCLUSIVE MODE")
            cur.execute(CONFIG_SQL)
            rows = [dict(r) for r in cur.fetchall()]
            cur.execute(LAST_MONTH_SQL)
            last = cur.fetchone()["max"]
            open_rows = {r["rule_code"]: r for r in _open_rows(rows)}
            versions = {r["rule_version"] for r in open_rows.values()}
            froms = {r["effective_from"] for r in open_rows.values()}
            if not open_rows or len(versions) != 1 or len(froms) != 1:
                raise RuleError("Phiên bản đang mở không đồng nhất. Cần sửa tay meta.dq_rule_config trước.")
            open_v, open_from = versions.pop(), froms.pop()
            if eff is None:
                eff = max(_add_months(last, 1), open_from) if last else open_from
            if last and eff <= last:
                first = _month(_add_months(last, 1))
                raise RuleError(f"File đến {_month(last)} đã nạp. Chọn tháng áp dụng từ {first}.")
            if eff < open_from:
                raise RuleError(f"Phiên bản {open_v} áp dụng từ {_month(open_from)}. Chọn tháng từ đó trở đi.")

            unknown = set(target) - set(open_rows)
            if unknown:
                raise RuleError(f"Không có rule: {', '.join(sorted(unknown))}.")
            new_cfg, changed = {}, []
            for code, r in open_rows.items():
                t = target.get(code, {})
                on = bool(t.get("on", r["is_active"]))
                params = _clean_params(code, r["params"], t.get("params"))
                if code in LOCKED_RULES and not on:
                    raise RuleError(f"{code}: {LOCKED_RULES[code]}")
                new_cfg[code] = (on, params)
                if on != r["is_active"] or params != r["params"]:
                    changed.append(code)
            if not changed:
                raise RuleError("Không có thay đổi nào so với phiên bản đang mở.")

            in_place = eff == open_from and not (last and open_from <= last)
            if in_place:
                new_v = open_v
                for code in changed:
                    on, params = new_cfg[code]
                    cur.execute("""UPDATE meta.dq_rule_config SET is_active = %s, params = %s::jsonb
                                   WHERE rule_code = %s AND rule_version = %s AND effective_from = %s""",
                                (on, json.dumps(params), code, open_v, open_from))
            else:
                new_v = _bump(open_v, {r["rule_version"] for r in rows})
                cur.execute("UPDATE meta.dq_rule_config SET effective_to = %s WHERE effective_to IS NULL", (eff,))
                for code, r in open_rows.items():
                    on, params = new_cfg[code]
                    cur.execute("""INSERT INTO meta.dq_rule_config
                                   (rule_code, rule_group, rule_version, effective_from, effective_to,
                                    is_active, params, description)
                                   VALUES (%s, %s, %s, %s, NULL, %s, %s::jsonb, %s)""",
                                (code, r["rule_group"], new_v, eff, on, json.dumps(params), r["description"]))
            _check_integrity(cur, eff)
            for code in changed:
                r = open_rows[code]
                cur.execute("""INSERT INTO meta.rule_change_log
                               (changed_by, object_type, object_code, version_from, version_to,
                                effective_from, old_value, new_value, reason)
                               VALUES (%s, 'rule', %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s)""",
                            (changed_by, code, open_v, new_v, eff,
                             json.dumps({"on": r["is_active"], "params": r["params"]}),
                             json.dumps({"on": new_cfg[code][0], "params": new_cfg[code][1]}), reason))
    except psycopg2.errors.CheckViolation as exc:
        raise RuleError("DB từ chối ngưỡng (meta.up01_valid_params): ngưỡng phải lớn hơn 0, "
                        "số khách Từ phải ≥ 1 và không lớn hơn Đến.") from exc
    except psycopg2.errors.LockNotAvailable as exc:
        raise RuleError("Bảng cấu hình đang bận (pipeline đang chạy?). Thử lại sau.") from exc
    return {"version": new_v, "effective_from": _month(eff), "changed": changed, "in_place": in_place}


def restore(version: str, effective_month: str | None, reason: str, changed_by: str) -> dict:
    """Tạo phiên bản mới có cấu hình giống một phiên bản cũ."""
    if len((reason or "").strip()) < 5:
        raise RuleError("Lý do thay đổi cần ít nhất 5 ký tự.")
    with get_readonly_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("""SELECT DISTINCT ON (rule_code) rule_code, is_active, params FROM meta.dq_rule_config
                       WHERE rule_version = %s ORDER BY rule_code, effective_from DESC""", (version,))
        rows = cur.fetchall()
    if not rows:
        raise RuleError(f"Không có phiên bản {version}.")
    target = {r["rule_code"]: {"on": r["is_active"], "params": r["params"]} for r in rows}
    return publish(target, effective_month, f"Khôi phục cấu hình {version}. {reason}".strip(), changed_by)
