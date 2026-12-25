"""Grounded chat orchestrator: NL -> LLM/Fallback SQL -> Guard -> Read-only DB -> Answer."""
import asyncio
from collections.abc import AsyncIterator
from typing import Any

from app.config import settings
from app.db import execute_safe_query
from app.services.intent_fallback import match_fallback_query
from app.services.llm_client import generate_sql_with_llm, synthesize_answer_with_llm
from app.sql_guard import UnsafeSQLError

COLUMN_LABELS_VI = {
    "total_trips": "Tổng chuyến",
    "clean_trips": "Chuyến sạch",
    "dq_issue_trips": "Chuyến gắn cờ DQ",
    "revenue_gross_usd": "Doanh thu gộp (USD)",
    "revenue_net_usd": "Doanh thu thuần (USD)",
    "avg_revenue_per_trip_usd": "TB/chuyến (USD)",
    "avg_revenue_per_day_usd": "TB/ngày (USD)",
    "avg_distance_miles": "Cự ly TB (dặm)",
    "avg_speed_mph": "Tốc độ TB (mph)",
    "tip_rate_pct": "Tỷ lệ tip (%)",
    "clean_rate_pct": "Tỷ lệ sạch (%)",
    "dq_issue_rate_pct": "Tỷ lệ DQ (%)",
    "year_number": "Năm",
    "year_month": "Tháng",
    "active_days": "Số ngày",
    "borough_name": "Quận",
    "zone_name": "Khu vực",
    "route_label": "Tuyến đường",
    "payment_type_name": "Thanh toán",
    "vendor_name": "Hãng",
    "share_pct": "Tỷ trọng (%)",
    "eligible_trips": "Chuyến đủ điều kiện",
    "total_tip_usd": "Tổng tip (USD)",
    "total_fare_usd": "Tổng cước (USD)",
    "load_status": "Trạng thái",
    "file_count": "Số tệp",
    "total_source_rows": "Dòng nguồn",
    "total_fact_rows": "Dòng Fact",
    "total_quarantine_rows": "Dòng cách ly",
}


def _fmt_num(val: Any, col: str) -> str:
    if val is None:
        return "—"
    if isinstance(val, bool):
        return "Có" if val else "Không"
    if isinstance(val, (int, float)):
        if col.endswith("_pct"):
            return f"{val:,.2f}%"
        if col.endswith("_usd"):
            return f"${val:,.2f}"
        if col in ("year_number", "active_days", "file_count"):
            return f"{int(val):,}"
        if isinstance(val, float) and not val.is_integer():
            return f"{val:,.2f}"
        return f"{int(val):,}"
    return str(val)


def format_grounded_answer(title: str, description: str, columns: list[str], rows: list[dict[str, Any]]) -> str:
    """Format DB result rows directly into concise, zero-hallucination Vietnamese prose."""
    if not rows:
        return f"**{title}**\n\nKhông tìm thấy dữ liệu phù hợp trong kho `DW_DB`."

    lines = [f"**{title}**", "", description, ""]
    if len(rows) == 1:
        row = rows[0]
        for col in columns:
            label = COLUMN_LABELS_VI.get(col, col)
            lines.append(f"- **{label}:** `{_fmt_num(row.get(col), col)}`")
    elif len(rows) == 2 and "year_month" in columns and "revenue_net_usd" in columns:
        r1, r2 = rows[0], rows[1]
        v1 = r1.get("revenue_net_usd") or 0
        v2 = r2.get("revenue_net_usd") or 0
        diff_pct = ((v2 - v1) / v1 * 100.0) if v1 else 0.0
        d1 = r1.get("avg_revenue_per_day_usd") or 0
        d2 = r2.get("avg_revenue_per_day_usd") or 0
        day_pct = ((d2 - d1) / d1 * 100.0) if d1 else 0.0
        lines.append(
            f"- Doanh thu thuần thay đổi từ **{_fmt_num(v1, 'revenue_net_usd')}** ({r1['year_month']}) "
            f"sang **{_fmt_num(v2, 'revenue_net_usd')}** ({r2['year_month']}): **{diff_pct:+.2f}%**."
        )
        lines.append(
            f"- Doanh thu bình quân ngày thay đổi từ **{_fmt_num(d1, 'avg_revenue_per_day_usd')}** "
            f"sang **{_fmt_num(d2, 'avg_revenue_per_day_usd')}**: **{day_pct:+.2f}%**."
        )
    else:
        lines.append(f"Tìm thấy **{len(rows)}** dòng kết quả trực tiếp từ `DW_DB` (chi tiết ở bảng bên dưới):")
        top = rows[0]
        first_col = columns[0]
        metric_col = next((c for c in ("total_trips", "revenue_net_usd", "file_count") if c in columns), None)
        if metric_col:
            lines.append(
                f"- Dẫn đầu: **{top.get(first_col)}** với **{_fmt_num(top.get(metric_col), metric_col)}**."
            )

    lines.append("")
    lines.append("_Số liệu được đọc trực tiếp từ PostgreSQL `DW_DB` (chế độ chỉ đọc)._")
    return "\n".join(lines)


async def run_grounded_chat(question: str, force_offline: bool = False) -> dict[str, Any]:
    """Execute full grounded chat pipeline and return structured JSON response.

    Flow:
    1. Query real read-only data from DW_DB (LLM NL->SQL guarded, with intent fallback).
    2. Send real DB rows + context to LLM API for natural, 100%-grounded Vietnamese explanation.
    3. Auto-fallback to deterministic local formatting when API key is missing or API fails.
    """
    mode = "fallback"
    provider_label = "Offline Fallback"
    fallback_reason: str | None = None
    query_id = "CUSTOM_LLM"
    title = "Kết quả truy vấn từ DW_DB"
    description = "Dữ liệu thực tế trả về từ câu SQL được AI sinh ra và kiểm tra an toàn chỉ đọc."
    sql_to_run = ""
    use_llm = (not force_offline) and settings.llm_enabled

    if use_llm:
        try:
            llm_out = await generate_sql_with_llm(question)
            sql_to_run = llm_out["sql"]
            provider_label = llm_out["provider"]
            mode = "llm"
            result = await asyncio.to_thread(execute_safe_query, sql_to_run)
        except Exception as exc:
            fallback_reason = f"SQL fallback: {exc}"
            spec = match_fallback_query(question)
            query_id, title, description, sql_to_run = spec.query_id, spec.title, spec.description, spec.sql
            result = await asyncio.to_thread(execute_safe_query, sql_to_run)
    else:
        if not force_offline and not settings.llm_enabled:
            fallback_reason = "Chưa cấu hình GEMINI_API_KEY / OPENAI_API_KEY / LLM_API_KEY trong .env."
        spec = match_fallback_query(question)
        query_id, title, description, sql_to_run = spec.query_id, spec.title, spec.description, spec.sql
        result = await asyncio.to_thread(execute_safe_query, sql_to_run)

    answer = format_grounded_answer(title, description, result["columns"], result["rows"])
    if use_llm and result["rows"]:
        try:
            synth = await synthesize_answer_with_llm(
                question=question,
                title=title,
                sql=result["sql"],
                rows=result["rows"],
            )
            if synth.get("answer"):
                answer = synth["answer"]
                provider_label = synth["provider"]
                mode = "llm"
        except Exception as exc:
            synth_err = f"LLM synthesis fallback: {exc}"
            fallback_reason = f"{fallback_reason} | {synth_err}" if fallback_reason else synth_err
            if mode != "llm":
                provider_label = "Offline Fallback (auto)"

    return {
        "question": question,
        "query_id": query_id,
        "title": title,
        "mode": mode,
        "provider": provider_label,
        "fallback_reason": fallback_reason,
        "answer_markdown": answer,
        "sql": result["sql"],
        "columns": result["columns"],
        "column_labels": [COLUMN_LABELS_VI.get(c, c) for c in result["columns"]],
        "rows": result["rows"],
        "row_count": result["row_count"],
        "elapsed_ms": result["elapsed_ms"],
    }


async def stream_grounded_chat(question: str, force_offline: bool = False) -> AsyncIterator[dict[str, Any]]:
    """Yield realtime Server-Sent Events for step progress + final grounded answer."""
    yield {"event": "status", "data": {"step": "analyzing", "message": "Đang phân tích câu hỏi & chuẩn bị SQL..."}}
    await asyncio.sleep(0.05)

    try:
        payload = await run_grounded_chat(question, force_offline=force_offline)
    except UnsafeSQLError as exc:
        yield {"event": "error", "data": {"message": f"Truy vấn bị chặn: {exc}"}}
        return
    except Exception as exc:
        yield {"event": "error", "data": {"message": f"Lỗi truy vấn DB: {exc}"}}
        return

    yield {
        "event": "status",
        "data": {
            "step": "verified",
            "message": f"Đã thực thi SQL chỉ đọc ({payload['elapsed_ms']} ms · {payload['row_count']} dòng).",
        },
    }
    await asyncio.sleep(0.05)

    # Stream answer text smoothly in short chunks for realtime chat UX
    words = payload["answer_markdown"].split(" ")
    chunk_size = 6
    for i in range(0, len(words), chunk_size):
        piece = " ".join(words[i : i + chunk_size])
        if i + chunk_size < len(words):
            piece += " "
        yield {"event": "token", "data": {"text": piece}}
        await asyncio.sleep(0.025)

    yield {"event": "done", "data": payload}
