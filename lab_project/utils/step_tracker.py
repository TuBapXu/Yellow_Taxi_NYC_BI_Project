"""
UP03: Shared metadata step tracker and watermark helper for Mage pipelines.

Writes per-block and per-file progress to meta.pipeline_step_run and updates
meta.etl_watermark while honoring all UP01 constraints:
  - uq_step_attempt : auto-increments attempt_no for retries within same run_id
  - ck_step_clock   : finished_at >= started_at
  - ck_step_end     : (status = 'RUNNING') = (finished_at IS NULL)
  - ck_step_failure : non-empty error_message required when status = 'FAILED'
  - ck_watermark_order / ck_watermark_owner on meta.etl_watermark
"""
import json
import os
import re
from contextlib import contextmanager
from datetime import datetime, timezone
from uuid import uuid4

import psycopg2
from psycopg2.extras import Json

_TRIPKEY_YM_RE = re.compile(r'(?:19|20)[0-9]{2}[-_](?:0[1-9]|1[0-2])')


def tripkey_bounds_for_dated_file(file_name: str | None) -> tuple[int, int] | None:
    """
    Trả về khoảng [lo, hi) của khóa chính TripKey BIGINT (YYYYMM * 10^9)
    khớp chính xác với stg_yellow_trips_typed.sql cho mọi tệp mang nhãn YYYY-MM.
    Trả về None với tệp mock không mang nhãn thời gian để tự fallback về lọc SourceFileID.
    """
    if not file_name:
        return None
    m = _TRIPKEY_YM_RE.search(str(file_name))
    if not m:
        return None
    ym = int(m.group(0).replace('-', '').replace('_', ''))
    return ym * 1_000_000_000, (ym + 1) * 1_000_000_000


def get_pg_conn():
    return psycopg2.connect(
        host=os.getenv('POSTGRES_HOST', 'postgres'),
        port=int(os.getenv('POSTGRES_PORT', 5432)),
        dbname=os.getenv('POSTGRES_DB', 'DW_DB'),
        user=os.getenv('POSTGRES_USER', 'postgres'),
        password=os.getenv('POSTGRES_PASSWORD', 'admin123'),
    )


def resolve_run_id(upstream_data=None, kwargs=None, prefix='backfill') -> str:
    """Resolve a consistent run_id across all blocks of a single pipeline run."""
    if isinstance(upstream_data, dict) and upstream_data.get('run_id'):
        return str(upstream_data['run_id'])
    kw = kwargs or {}
    if kw.get('run_id'):
        return str(kw['run_id'])
    if kw.get('pipeline_run_id') is not None:
        return f"mage_run_{kw['pipeline_run_id']}"
    ts = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    return f"{prefix}_{ts}_{uuid4().hex[:6]}"


def _non_neg_int(val):
    if val is None:
        return None
    n = int(val)
    return n if n >= 0 else 0


class StepContext:
    """Mutable state attached to an active meta.pipeline_step_run record."""

    def __init__(self, step_run_id: int, attempt_no: int, details: dict | None = None):
        self.step_run_id = step_run_id
        self.attempt_no = attempt_no
        self.rows_in = None
        self.rows_out = None
        self.quarantine_rows = None
        self.batch_id = None
        self.skipped = False
        self.details = dict(details or {})

    def set_metrics(
        self,
        *,
        rows_in=None,
        rows_out=None,
        quarantine_rows=None,
        batch_id=None,
        details: dict | None = None,
    ):
        if rows_in is not None:
            self.rows_in = _non_neg_int(rows_in)
        if rows_out is not None:
            self.rows_out = _non_neg_int(rows_out)
        if quarantine_rows is not None:
            self.quarantine_rows = _non_neg_int(quarantine_rows)
        if batch_id is not None:
            self.batch_id = str(batch_id)
        if details:
            self.details.update(details)

    def mark_skipped(self, reason: str, details: dict | None = None):
        self.skipped = True
        self.details['skip_reason'] = reason
        if details:
            self.details.update(details)


@contextmanager
def track_step(
    pipeline_name: str,
    run_id: str,
    block_uuid: str,
    *,
    file_id: int | None = None,
    batch_id: str | None = None,
    rows_in: int | None = None,
    details: dict | None = None,
):
    """
    Record a block or file execution in meta.pipeline_step_run using a dedicated
    autocommitted connection so progress is visible immediately and survives
    rollbacks on the worker connection.
    """
    initial_details = dict(details or {})
    init_rows_in = _non_neg_int(rows_in)

    conn = get_pg_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT COALESCE(MAX(attempt_no), 0) + 1
                FROM meta.pipeline_step_run
                WHERE pipeline_name = %s
                  AND run_id = %s
                  AND block_uuid = %s
                  AND file_id IS NOT DISTINCT FROM %s
                """,
                (pipeline_name, run_id, block_uuid, file_id),
            )
            attempt_no = int(cur.fetchone()[0])

            cur.execute(
                """
                INSERT INTO meta.pipeline_step_run (
                    pipeline_name, run_id, block_uuid, batch_id, file_id,
                    attempt_no, status, started_at, rows_in, details
                )
                VALUES (%s, %s, %s, %s, %s, %s, 'RUNNING', clock_timestamp(), %s, %s)
                RETURNING step_run_id
                """,
                (
                    pipeline_name,
                    run_id,
                    block_uuid,
                    batch_id,
                    file_id,
                    attempt_no,
                    init_rows_in,
                    Json(initial_details),
                ),
            )
            step_run_id = int(cur.fetchone()[0])
        conn.commit()
    finally:
        conn.close()

    ctx = StepContext(step_run_id=step_run_id, attempt_no=attempt_no, details=initial_details)
    ctx.rows_in = init_rows_in
    ctx.batch_id = batch_id

    try:
        yield ctx
    except Exception as exc:
        err_msg = (str(exc).strip() or type(exc).__name__)[:2000]
        _finish_step(ctx, status='FAILED', error_message=err_msg)
        raise
    else:
        final_status = 'SKIPPED' if ctx.skipped else 'SUCCESS'
        _finish_step(ctx, status=final_status, error_message=None)


def _finish_step(ctx: StepContext, status: str, error_message: str | None):
    conn = get_pg_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE meta.pipeline_step_run
                SET status = %s,
                    finished_at = GREATEST(clock_timestamp(), started_at),
                    batch_id = COALESCE(%s, batch_id),
                    rows_in = COALESCE(%s, rows_in),
                    rows_out = COALESCE(%s, rows_out),
                    quarantine_rows = COALESCE(%s, quarantine_rows),
                    error_message = %s,
                    details = %s
                WHERE step_run_id = %s
                """,
                (
                    status,
                    ctx.batch_id,
                    ctx.rows_in,
                    ctx.rows_out,
                    ctx.quarantine_rows,
                    error_message,
                    Json(ctx.details, dumps=lambda obj: json.dumps(obj, default=str)),
                    ctx.step_run_id,
                ),
            )
        conn.commit()
    finally:
        conn.close()


def open_watermark_run(pipeline_name: str, run_id: str) -> dict:
    """Open a watermark window (cet + active_run_id) at pipeline start."""
    conn = get_pg_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO meta.etl_watermark (pipeline_name)
                VALUES (%s)
                ON CONFLICT (pipeline_name) DO NOTHING
                """,
                (pipeline_name,),
            )
            cur.execute(
                """
                UPDATE meta.etl_watermark
                SET cet = GREATEST(clock_timestamp(), COALESCE(lset, clock_timestamp())),
                    active_run_id = %s,
                    updated_at = clock_timestamp()
                WHERE pipeline_name = %s
                RETURNING lset, cet, active_run_id, last_success_run_id
                """,
                (run_id, pipeline_name),
            )
            row = cur.fetchone()
        conn.commit()
    finally:
        conn.close()
    return {
        'lset': row[0].isoformat() if row[0] else None,
        'cet': row[1].isoformat() if row[1] else None,
        'active_run_id': row[2],
        'last_success_run_id': row[3],
    }


def complete_watermark_run(pipeline_name: str, run_id: str) -> dict:
    """Advance lset to cet and release active lock only after final gate PASS."""
    conn = get_pg_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO meta.etl_watermark (pipeline_name)
                VALUES (%s)
                ON CONFLICT (pipeline_name) DO NOTHING
                """,
                (pipeline_name,),
            )
            cur.execute(
                """
                UPDATE meta.etl_watermark
                SET lset = GREATEST(
                        COALESCE(cet, clock_timestamp()),
                        COALESCE(lset, clock_timestamp())
                    ),
                    last_success_run_id = %s,
                    cet = NULL,
                    active_run_id = NULL,
                    updated_at = clock_timestamp()
                WHERE pipeline_name = %s
                RETURNING lset, cet, active_run_id, last_success_run_id
                """,
                (run_id, pipeline_name),
            )
            row = cur.fetchone()
        conn.commit()
    finally:
        conn.close()
    return {
        'lset': row[0].isoformat() if row[0] else None,
        'cet': row[1].isoformat() if row[1] else None,
        'active_run_id': row[2],
        'last_success_run_id': row[3],
    }


def release_watermark_run(pipeline_name: str, run_id: str):
    """Release active watermark lock without advancing lset (e.g. on gate failure)."""
    conn = get_pg_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE meta.etl_watermark
                SET cet = NULL,
                    active_run_id = NULL,
                    updated_at = clock_timestamp()
                WHERE pipeline_name = %s
                  AND active_run_id = %s
                """,
                (pipeline_name, run_id),
            )
        conn.commit()
    finally:
        conn.close()
