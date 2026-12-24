"""HTML page routes sharing the unified NYC Yellow Taxi BI layout."""
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.config import settings
from app.db import check_db_health, execute_safe_query
from app.services.sql_catalog import EXAMPLE_QUESTIONS

templates = Jinja2Templates(directory=str(Path(__file__).resolve().parents[1] / "templates"))
router = APIRouter(include_in_schema=False)


def _base_ctx(request: Request, active_page: str, page_title: str) -> dict:
    return {
        "request": request,
        "app_title": settings.app_title,
        "active_page": active_page,
        "page_title": page_title,
        "llm_mode": "ai" if settings.llm_enabled else "offline",
        "llm_label": f"{settings.resolved_provider}:{settings.resolved_model}" if settings.llm_enabled else "Offline Fallback + SQL",
    }


@router.get("/")
async def root_redirect():
    return RedirectResponse(url="/chat", status_code=302)


@router.get("/chat", response_class=HTMLResponse)
async def chat_page(request: Request):
    ctx = _base_ctx(request, "chat", "Chatbox AI · Đối chứng SQL")
    ctx["examples"] = EXAMPLE_QUESTIONS
    return templates.TemplateResponse("chat.html", ctx)


@router.get("/rules", response_class=HTMLResponse)
async def rules_page(request: Request):
    """Shared tab shell ready for Ngọc Bình to attach dynamic DQ rule & KPI toggle forms."""
    dq_rules = []
    kpis = []
    db_error = None
    try:
        dq_res = execute_safe_query(
            """
            SELECT rule_code, rule_group, rule_version, effective_from, effective_to, is_active, description
            FROM meta.dq_rule_config
            ORDER BY rule_group, rule_code, effective_from DESC
            """,
            max_rows=100,
        )
        dq_rules = dq_res["rows"]
        kpi_res = execute_safe_query(
            """
            SELECT kpi_code, kpi_version, kpi_name, unit, is_active, formula
            FROM meta.kpi_definition
            ORDER BY kpi_code
            """,
            max_rows=50,
        )
        kpis = kpi_res["rows"]
    except Exception as exc:
        db_error = str(exc)

    ctx = _base_ctx(request, "rules", "DQ Rule & KPI Động (Khung chờ tích hợp)")
    ctx["dq_rules"] = dq_rules
    ctx["kpis"] = kpis
    ctx["db_error"] = db_error
    return templates.TemplateResponse("rules_placeholder.html", ctx)


@router.get("/status", response_class=HTMLResponse)
async def status_page(request: Request):
    health = check_db_health()
    recent_runs = []
    files_summary = []
    if health.get("ok"):
        try:
            runs_res = execute_safe_query(
                """
                SELECT pipeline_name, run_id, run_status, total_rows_in, total_rows_out,
                       total_duration_seconds, started_at
                FROM meta.v_pipeline_run_summary
                ORDER BY started_at DESC
                LIMIT 8
                """,
                max_rows=8,
            )
            recent_runs = runs_res["rows"]
            files_res = execute_safe_query(
                """
                SELECT load_status, COUNT(*)::int AS file_count,
                       COALESCE(SUM(fact_rows), 0)::bigint AS fact_rows
                FROM meta.file_manifest
                GROUP BY load_status
                ORDER BY file_count DESC
                """,
                max_rows=20,
            )
            files_summary = files_res["rows"]
        except Exception:
            pass

    ctx = _base_ctx(request, "status", "Trạng thái hệ thống & Kho dữ liệu")
    ctx["health"] = health
    ctx["recent_runs"] = recent_runs
    ctx["files_summary"] = files_summary
    return templates.TemplateResponse("status.html", ctx)
