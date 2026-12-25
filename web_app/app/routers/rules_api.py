"""API cho trang DQ Rule & KPI (NBINH). Ghi vào meta qua app.services.*, không nhận SQL từ người dùng."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services import dq_stats, kpi_service, rule_service
from app.services.rule_catalog import (
    DIM_VN, EDITABLE_PARAMS, GROUP_FLAG, GROUP_KPIS, GROUP_ORDER, GROUP_VN, KPI_GROUP, KPI_GROUP_VN, KPI_OPS,
    RULE_DIM,
)
from app.services.rule_service import RuleError

router = APIRouter(prefix="/api/dq", tags=["dq-rule-kpi"])
MIGRATION_HINT = ("Chưa có bảng meta.rule_change_log / meta.dq_stats_snapshot. Chạy một lần: "
                  "docker exec -i lab-postgres psql -U postgres -d DW_DB < postgres/init/08_rule_kpi_ui.sql")


class RuleChange(BaseModel):
    code: str
    on: bool
    params: dict = Field(default_factory=dict)


class RuleSave(BaseModel):
    changes: list[RuleChange]
    effective_month: str | None = None  # bỏ trống: áp dụng từ lần nạp tiếp theo
    reason: str
    changed_by: str


class RuleRestore(BaseModel):
    version: str
    effective_month: str | None = None
    reason: str = ""
    changed_by: str


class KpiChange(BaseModel):
    code: str
    on: bool
    op: str | None = None
    thr: float | None = None


class KpiSave(BaseModel):
    changes: list[KpiChange]
    reason: str
    changed_by: str


def _guard(fn, *args):
    if not dq_stats.schema_ready():
        raise HTTPException(status_code=409, detail=MIGRATION_HINT)
    try:
        return fn(*args)
    except RuleError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/state")
def state():
    rules = rule_service.load_rule_state()
    ready = dq_stats.schema_ready()
    group_of = {r["code"]: r["group"] for r in rules["rules"]}
    sums = kpi_service.load_sums()
    return {
        "schema_ready": ready,
        "migration_hint": None if ready else MIGRATION_HINT,
        "rules": rules,
        "kpis": kpi_service.load_kpi_state(sums),
        "kpi_sums": sums,
        "stats": dq_stats.summarize(group_of) if ready else None,
        "stats_job": dq_stats.refresh_status(),
        "log": kpi_service.load_log() if ready else [],
        "catalog": {
            "group_vn": GROUP_VN, "group_flag": GROUP_FLAG, "group_order": GROUP_ORDER, "group_kpis": GROUP_KPIS,
            "dim_vn": DIM_VN, "rule_dim": RULE_DIM, "params": EDITABLE_PARAMS, "kpi_ops": KPI_OPS,
            "kpi_group": KPI_GROUP, "kpi_group_vn": KPI_GROUP_VN,
        },
    }


@router.post("/rules")
def save_rules(req: RuleSave):
    target = {c.code: {"on": c.on, "params": c.params} for c in req.changes}
    return _guard(rule_service.publish, target, req.effective_month, req.reason, req.changed_by)


@router.post("/rules/restore")
def restore_rules(req: RuleRestore):
    return _guard(rule_service.restore, req.version, req.effective_month, req.reason, req.changed_by)


@router.post("/kpis")
def save_kpis(req: KpiSave):
    return _guard(kpi_service.save_kpis, [c.model_dump() for c in req.changes], req.reason, req.changed_by)


@router.post("/stats/refresh")
def refresh_stats():
    if not dq_stats.schema_ready():
        raise HTTPException(status_code=409, detail=MIGRATION_HINT)
    return dq_stats.start_refresh()


@router.get("/stats/status")
def stats_status():
    return dq_stats.refresh_status()
