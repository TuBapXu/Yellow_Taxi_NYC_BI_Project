"""Read-only PostgreSQL access helpers for DW_DB."""
from contextlib import contextmanager
from decimal import Decimal
from datetime import date, datetime
import time
from typing import Any

import psycopg2
from psycopg2.extras import RealDictCursor

from app.config import settings
from app.sql_guard import validate_readonly_sql


def _serialize_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


@contextmanager
def get_readonly_connection(timeout_ms: int | None = None):
    """Open a PostgreSQL connection strictly locked to READ ONLY mode."""
    conn = psycopg2.connect(
        host=settings.pg_host,
        port=settings.pg_port,
        dbname=settings.pg_db,
        user=settings.pg_user,
        password=settings.pg_password,
        connect_timeout=5,
        options=(f"-c default_transaction_read_only=on "
                 f"-c statement_timeout={timeout_ms or settings.sql_timeout_ms} -c jit=off"),
    )
    conn.set_session(readonly=True, autocommit=True)
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def get_meta_write_connection():
    """Writable connection used ONLY by app.services.rule_service / kpi_service / dq_stats.

    Each call is one transaction: commit when the block ends, rollback on error.
    Those services run fixed, parameterized statements against meta.dq_rule_config,
    meta.kpi_definition, meta.rule_change_log and meta.dq_stats_snapshot; no user SQL reaches here.
    """
    conn = psycopg2.connect(
        host=settings.pg_host,
        port=settings.pg_port,
        dbname=settings.pg_db,
        user=settings.pg_user,
        password=settings.pg_password,
        connect_timeout=5,
        options=f"-c statement_timeout={settings.sql_timeout_ms} -c lock_timeout=5000",
    )
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def execute_safe_query(sql: str, params: tuple | None = None, max_rows: int | None = None) -> dict[str, Any]:
    """Validate and execute a read-only SQL query, returning rows, columns, and timing."""
    limit = max_rows or settings.sql_max_rows
    safe_sql = validate_readonly_sql(sql, max_rows=limit)
    t0 = time.perf_counter()
    with get_readonly_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(safe_sql, params)
            columns = [desc[0] for desc in cur.description] if cur.description else []
            raw_rows = cur.fetchmany(limit)
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
    rows = [{k: _serialize_value(v) for k, v in dict(r).items()} for r in raw_rows]
    return {
        "sql": safe_sql,
        "columns": columns,
        "rows": rows,
        "row_count": len(rows),
        "elapsed_ms": elapsed_ms,
    }


def check_db_health() -> dict[str, Any]:
    """Quick connectivity & warehouse summary check."""
    try:
        res = execute_safe_query(
            """
            SELECT
                current_database() AS database_name,
                (SELECT COUNT(*) FROM meta.file_manifest WHERE load_status = 'PUBLISHED') AS published_files,
                (SELECT COUNT(*) FROM meta.dq_rule_config) AS dq_rule_count,
                (SELECT COUNT(*) FROM meta.kpi_definition WHERE is_active) AS active_kpi_count
            """,
            max_rows=1,
        )
        row = res["rows"][0] if res["rows"] else {}
        return {"ok": True, "elapsed_ms": res["elapsed_ms"], **row}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
