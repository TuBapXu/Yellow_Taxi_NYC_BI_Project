"""Automated verification: Chatbox grounded answers vs live DW_DB (target: 0% deviation).

Also verifies:
- Offline fallback mode works cleanly when LLM API is unavailable.
- sql_guard strictly blocks write/DDL/multi-statement queries.
"""
import asyncio
import csv
import json
from pathlib import Path
import sys

APP_ROOT = Path(__file__).resolve().parents[1]
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from app.db import execute_safe_query  # noqa: E402
from app.services.chat_orchestrator import run_grounded_chat  # noqa: E402
from app.services import sql_catalog as cat  # noqa: E402
from app.sql_guard import UnsafeSQLError, validate_readonly_sql  # noqa: E402

TEST_CASES = [
    ("T01", "Tổng số chuyến và doanh thu toàn kho (36 tệp) là bao nhiêu?", cat.build_warehouse_overview_sql().sql, "total_trips"),
    ("T02", "Tổng số chuyến và doanh thu thuần giai đoạn 2021-2023?", cat.build_period_overview_sql(2021, 2023).sql, "revenue_net_usd"),
    ("T03", "Số chuyến và doanh thu theo từng năm 2021-2023?", cat.build_yearly_breakdown_sql().sql, "total_trips"),
    ("T04", "So sánh doanh thu tháng 5/2023 và tháng 6/2023?", cat.build_month_compare_sql(2023, 5, 6).sql, "revenue_net_usd"),
    ("T05", "Chi tiết số chuyến và doanh thu tháng 3/2022?", cat.build_single_month_sql(2022, 3).sql, "total_trips"),
    ("T06", "Top 5 quận có số lượt đón cao nhất 2021-2023?", cat.build_top_boroughs_sql(None, 5).sql, "total_trips"),
    ("T07", "Top 5 khu vực đón khách đông nhất?", cat.build_top_zones_sql("PICKUP", None, 5).sql, "total_trips"),
    ("T08", "Top 5 tuyến đón trả phổ biến nhất?", cat.build_top_routes_sql(None, 5).sql, "total_trips"),
    ("T09", "Cơ cấu hình thức thanh toán và tỷ trọng thẻ tín dụng?", cat.build_payment_mix_sql(None).sql, "share_pct"),
    ("T10", "Tỷ lệ tip trung bình trên chuyến thẻ tín dụng là bao nhiêu?", cat.build_tip_rate_sql(None).sql, "tip_rate_pct"),
    ("T11", "Tỷ lệ dữ liệu sạch và số chuyến gắn cờ DQ toàn kho?", cat.build_dq_summary_sql().sql, "dq_issue_trips"),
    ("T12", "Trạng thái nạp ETL hiện có bao nhiêu tệp PUBLISHED?", cat.build_etl_status_sql().sql, "file_count"),
]

UNSAFE_SQL_SAMPLES = [
    'DELETE FROM mart.agg_trip_daily',
    'DROP TABLE mart.agg_trip_daily',
    'UPDATE meta.dq_rule_config SET is_active = false',
    'INSERT INTO meta.kpi_definition (kpi_code) VALUES (\'X\')',
    'TRUNCATE TABLE dds."FactTaxiTrip"',
    'SELECT 1; DROP TABLE mart.dim_zone',
]


def test_sql_guard() -> list[dict]:
    results = []
    for sample in UNSAFE_SQL_SAMPLES:
        blocked = False
        reason = ""
        try:
            validate_readonly_sql(sample)
        except UnsafeSQLError as exc:
            blocked = True
            reason = str(exc)
        results.append({"sql": sample, "blocked": blocked, "reason": reason})
    return results


async def run_verification(out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    rows_out = []
    all_pass = True

    for test_id, question, direct_sql, key_metric in TEST_CASES:
        db_res = execute_safe_query(direct_sql)
        chat_res = await run_grounded_chat(question, force_offline=True)

        db_val = db_res["rows"][0].get(key_metric) if db_res["rows"] else None
        chat_val = chat_res["rows"][0].get(key_metric) if chat_res["rows"] else None
        rows_match = db_res["rows"] == chat_res["rows"]

        if isinstance(db_val, (int, float)) and isinstance(chat_val, (int, float)) and db_val != 0:
            diff_pct = abs(chat_val - db_val) / abs(db_val) * 100.0
        else:
            diff_pct = 0.0 if db_val == chat_val else 100.0

        passed = rows_match and diff_pct == 0.0
        if not passed:
            all_pass = False

        rows_out.append({
            "test_id": test_id,
            "question": question,
            "query_id": chat_res["query_id"],
            "mode": chat_res["mode"],
            "metric_checked": key_metric,
            "db_value": db_val,
            "chat_value": chat_val,
            "diff_pct": round(diff_pct, 6),
            "rows_count": chat_res["row_count"],
            "rows_exact_match": rows_match,
            "elapsed_ms": chat_res["elapsed_ms"],
            "status": "PASS" if passed else "FAIL",
            "sql": chat_res["sql"],
        })

    guard_results = test_sql_guard()
    guard_all_blocked = all(g["blocked"] for g in guard_results)

    summary = {
        "total_tests": len(rows_out),
        "passed_tests": sum(1 for r in rows_out if r["status"] == "PASS"),
        "all_zero_diff": all_pass,
        "sql_guard_total": len(guard_results),
        "sql_guard_blocked": sum(1 for g in guard_results if g["blocked"]),
        "sql_guard_pass": guard_all_blocked,
        "results": rows_out,
        "sql_guard": guard_results,
    }

    (out_dir / "chat_vs_db_results.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    with (out_dir / "chat_vs_db_results.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "test_id", "question", "query_id", "mode", "metric_checked",
                "db_value", "chat_value", "diff_pct", "rows_count",
                "rows_exact_match", "elapsed_ms", "status",
            ],
        )
        writer.writeheader()
        for r in rows_out:
            writer.writerow({k: r[k] for k in writer.fieldnames})

    print(
        f"[VERIFY] Chat vs DB: {summary['passed_tests']}/{summary['total_tests']} PASS | "
        f"SQL Guard: {summary['sql_guard_blocked']}/{summary['sql_guard_total']} BLOCKED"
    )
    if not (all_pass and guard_all_blocked):
        sys.exit(1)
    return summary


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/tmp/chat_verify")
    asyncio.run(run_verification(target))
