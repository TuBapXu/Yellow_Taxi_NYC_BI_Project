"""Health check and read-only metadata API (with clean integration contract for Ngọc Bình)."""
from fastapi import APIRouter

from app.config import settings
from app.db import check_db_health, execute_safe_query

router = APIRouter(prefix="/api", tags=["meta"])


@router.get("/health")
async def health():
    db = check_db_health()
    return {
        "status": "ok" if db.get("ok") else "degraded",
        "app_version": settings.app_version,
        "llm_mode": "ai" if settings.llm_enabled else "offline",
        "llm_provider": settings.resolved_provider,
        "database": db,
    }


@router.get("/overview")
async def overview():
    """Fast KPI summary directly from mart.agg_trip_daily (2021-2023)."""
    res = execute_safe_query(
        """
        SELECT
            SUM(a.trip_count)::bigint AS total_trips,
            ROUND(SUM(a.revenue_net), 2) AS revenue_net_usd,
            ROUND((SUM(a.trip_count) - SUM(a.trip_count_dq_issue)) * 100.0 / NULLIF(SUM(a.trip_count), 0), 2) AS clean_rate_pct
        FROM mart.agg_trip_daily a
        JOIN mart.dim_date d ON d."DateKey" = a.pickup_date_key
        WHERE d."YearNumber" BETWEEN 2021 AND 2023
        """,
        max_rows=1,
    )
    return {"period": "2021-2023", "metrics": res["rows"][0] if res["rows"] else {}, "elapsed_ms": res["elapsed_ms"]}


@router.get("/rules/preview")
async def preview_rules():
    """Read-only preview of meta.dq_rule_config and meta.kpi_definition."""
    rules = execute_safe_query(
        """
        SELECT rule_code, rule_group, rule_version, effective_from, effective_to, is_active, description
        FROM meta.dq_rule_config
        ORDER BY rule_group, rule_code, effective_from DESC
        """,
        max_rows=100,
    )
    kpis = execute_safe_query(
        """
        SELECT kpi_code, kpi_version, kpi_name, formula, unit, is_active
        FROM meta.kpi_definition
        ORDER BY kpi_code
        """,
        max_rows=50,
    )
    return {"dq_rules": rules["rows"], "kpis": kpis["rows"]}
