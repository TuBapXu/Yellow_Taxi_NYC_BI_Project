import json
import os
import re
import subprocess
import time
from pathlib import Path

import psycopg2

from lab_project.utils.step_tracker import resolve_run_id, track_step, tripkey_bounds_for_dated_file

_HYBRID_LOG_RE = re.compile(
    r'\[HYBRID-FACT\]\s+file=(?P<file>\S+)\s+\|\s+mode=(?P<mode>\S+)\s+\|\s+'
    r'inserted=(?P<inserted>\d+)\s+\|\s+updated=(?P<updated>\d+)\s+\|\s+'
    r'deleted=(?P<deleted>\d+)\s+\|\s+unchanged=(?P<unchanged>\d+)'
)


def _parse_hybrid_stats(dbt_output: str) -> list[dict]:
    stats: list[dict] = []
    for m in _HYBRID_LOG_RE.finditer(dbt_output or ''):
        stats.append({
            'file_name': m.group('file'),
            'load_mode': m.group('mode'),
            'rows_inserted': int(m.group('inserted')),
            'rows_updated': int(m.group('updated')),
            'rows_deleted': int(m.group('deleted')),
            'rows_unchanged': int(m.group('unchanged')),
        })
    return stats

if 'transformer' not in globals():
    from mage_ai.data_preparation.decorators import transformer
if 'test' not in globals():
    from mage_ai.data_preparation.decorators import test


def _resolve_scope_vars(kwargs: dict, upstream_data: dict | None = None, files_for_transform: list[str] | None = None) -> dict:
    dbt_vars = {}
    target_file = kwargs.get('target_file') or kwargs.get('source_file_name')
    if not target_file:
        fp = kwargs.get('file_pattern')
        if isinstance(fp, str) and fp and not any(ch in fp for ch in '*?['):
            target_file = fp

    if target_file:
        dbt_vars['source_file_name'] = str(target_file)
    elif files_for_transform:
        if len(files_for_transform) == 1:
            dbt_vars['source_file_name'] = str(files_for_transform[0])
        else:
            dbt_vars['source_file_names'] = [str(f) for f in files_for_transform]
    else:
        load_batch_id = kwargs.get('load_batch_id')
        if not load_batch_id and isinstance(upstream_data, dict):
            load_batch_id = upstream_data.get('batch_id')
        if load_batch_id:
            dbt_vars['load_batch_id'] = str(load_batch_id)
    return dbt_vars


def _sync_manifest_fact_rows(target_file=None, target_files=None, load_batch_id=None) -> dict:
    """
    UP04/UP05+: Đồng bộ meta.file_manifest.fact_rows từ dds.FactTaxiTrip
    và chuyển load_status sang 'FACT_LOADED' cho đúng các file vừa nạp.
    """
    conn = psycopg2.connect(
        host=os.getenv('POSTGRES_HOST', 'postgres'),
        port=int(os.getenv('POSTGRES_PORT', 5432)),
        dbname=os.getenv('POSTGRES_DB', 'DW_DB'),
        user=os.getenv('POSTGRES_USER', 'postgres'),
        password=os.getenv('POSTGRES_PASSWORD', 'admin123')
    )
    by_file = {}
    try:
        with conn.cursor() as cur:
            if target_file:
                files = [str(target_file)]
            elif target_files:
                files = sorted(str(f) for f in target_files)
            elif load_batch_id:
                cur.execute(
                    'SELECT DISTINCT source_file_name FROM staging.raw_yellow_trips WHERE load_batch_id = %s ORDER BY 1',
                    (str(load_batch_id),),
                )
                files = [r[0] for r in cur.fetchall()]
            else:
                cur.execute('SELECT DISTINCT source_file_name FROM staging.raw_yellow_trips ORDER BY 1')
                files = [r[0] for r in cur.fetchall()]

            for fname in files:
                bounds = tripkey_bounds_for_dated_file(fname)
                if bounds is not None:
                    lo, hi = bounds
                    cur.execute(
                        """
                        SELECT COUNT(*)
                        FROM dds."FactTaxiTrip" f
                        JOIN meta.file_manifest m ON m.file_id = f."SourceFileID"
                        WHERE f."TripKey" >= %s AND f."TripKey" < %s
                          AND m.file_name = %s
                        """,
                        (lo, hi, fname),
                    )
                else:
                    cur.execute(
                        """
                        SELECT COUNT(*)
                        FROM dds."FactTaxiTrip" f
                        JOIN meta.file_manifest m ON m.file_id = f."SourceFileID"
                        WHERE m.file_name = %s
                        """,
                        (fname,),
                    )
                cnt = int(cur.fetchone()[0])
                cur.execute(
                    """
                    UPDATE meta.file_manifest
                    SET fact_rows = %s,
                        load_status = 'FACT_LOADED',
                        last_updated_at = CURRENT_TIMESTAMP
                    WHERE file_name = %s
                    """,
                    (cnt, fname)
                )
                by_file[fname] = cnt
        conn.commit()
    finally:
        conn.close()
    return by_file


@transformer
def dbt_fact_incremental(*args, **kwargs):
    """
    UP04/UP05+ + Task T03: Transformer nạp dbt Incremental vào bảng dds."FactTaxiTrip".
    - Hỗ trợ Stage-Level Checkpoint Resume: bỏ qua khi toàn bộ tệp đợt chạy đã đạt FACT_LOADED hoặc AUDITED.
    - Hỗ trợ nạp nhiều file kể cả khi kết hợp tệp mới và tệp RESUME_STAGED (khác load_batch_id) qua var source_file_names.
    - 11 Role-playing FKs, 13 Measures & 7 DQ Flags
    - Chiến lược xóa gọn theo SourceFileID + append tăng dần theo TripKey BIGINT đảm bảo tính Idempotent và tốc độ cao
    - Đồng bộ fact_rows và cập nhật load_status = 'FACT_LOADED' trên meta.file_manifest
    """
    upstream_data = args[0] if args and isinstance(args[0], dict) else {}
    if kwargs.get('run_id'):
        run_id = str(kwargs['run_id'])
    elif upstream_data.get('run_id'):
        run_id = str(upstream_data['run_id'])
    else:
        run_id = resolve_run_id(kwargs=kwargs, prefix='master')

    batch_id = kwargs.get('load_batch_id') or upstream_data.get('batch_id')
    resumed_files = dict(upstream_data.get('resumed_files') or {})
    has_resume_contract = 'files_for_transform' in upstream_data
    files_for_transform = (
        list(upstream_data.get('files_for_transform') or [])
        if has_resume_contract
        else ([] if upstream_data.get('skipped') is True else list(upstream_data.get('staged_files') or []))
    )
    files_for_audit = (
        list(upstream_data.get('files_for_audit') or [])
        if 'files_for_audit' in upstream_data
        else list(files_for_transform)
    )
    files_for_publish = (
        list(upstream_data.get('files_for_publish') or [])
        if 'files_for_publish' in upstream_data
        else list(files_for_audit)
    )

    root = (
        Path(__file__).resolve().parents[2]
        if '__file__' in globals()
        else (Path('/home/src') if Path('/home/src/lab_project').exists() else Path.cwd())
    )
    dbt_dir = root / 'dbt_project'

    dbt_vars = _resolve_scope_vars(kwargs, upstream_data=upstream_data, files_for_transform=files_for_transform)
    cmd = ['dbt', 'run', '--select', 'FactTaxiTrip']
    if dbt_vars:
        cmd.extend(['--vars', json.dumps(dbt_vars)])

    with track_step(
        'master_etl_pipeline',
        run_id,
        'dbt_fact_incremental',
        batch_id=batch_id,
        details={
            'scope_vars': dbt_vars,
            'files_for_transform': files_for_transform,
            'resumed_files': resumed_files,
        },
    ) as step:
        if upstream_data.get('skipped') is True:
            step.mark_skipped('NO_NEW_FILES_STAGED')
            print("[SKIP] Không có tệp mới ở staging -> bỏ qua dbt_fact_incremental.")
            return {
                'run_id': run_id,
                'batch_id': batch_id,
                'resumed_files': resumed_files,
                'files_for_transform': [],
                'files_for_audit': [],
                'files_for_publish': [],
                'skipped': True,
                'step_skipped': True,
                'status': 'SKIPPED',
                'duration_seconds': 0.0,
                'scope_vars': {},
                'fact_rows_by_file': {},
                'dbt_output': '',
            }

        if has_resume_contract and len(files_for_transform) == 0:
            skip_reason = 'RESUMED_FROM_FACT_LOADED' if files_for_audit else 'RESUMED_FROM_AUDITED'
            step.mark_skipped(
                skip_reason,
                details={
                    'files_for_audit': files_for_audit,
                    'files_for_publish': files_for_publish,
                    'resumed_files': resumed_files,
                },
            )
            print(
                f"[RESUME SKIP] Bỏ qua dbt_fact_incremental ({skip_reason}) -> "
                f"chuyển tiếp sang kiểm toán/publish (files_for_audit={files_for_audit}, files_for_publish={files_for_publish})."
            )
            return {
                'run_id': run_id,
                'batch_id': batch_id,
                'resumed_files': resumed_files,
                'files_for_transform': [],
                'files_for_audit': files_for_audit,
                'files_for_publish': files_for_publish,
                'skipped': False,
                'step_skipped': True,
                'status': 'SKIPPED',
                'duration_seconds': 0.0,
                'scope_vars': {},
                'fact_rows_by_file': {},
                'dbt_output': '',
            }

        t0 = time.time()
        print(f"[START] Đang chạy {' '.join(cmd)}...")
        env = os.environ.copy()
        env['PGOPTIONS'] = (env.get('PGOPTIONS', '') + ' -c jit=off').strip()
        res = subprocess.run(cmd, cwd=dbt_dir, env=env, capture_output=True, text=True, close_fds=True)
        duration = round(time.time() - t0, 2)

        if res.returncode != 0:
            print("[ERROR] dbt FactTaxiTrip thất bại:")
            print(res.stderr or res.stdout)
            raise RuntimeError(f"dbt run FactTaxiTrip failed with exit code {res.returncode}")

        hybrid_stats = _parse_hybrid_stats((res.stdout or '') + '\n' + (res.stderr or ''))
        for hs in hybrid_stats:
            print(
                f"  -> [HYBRID-{hs['load_mode']}] {hs['file_name']}: "
                f"inserted={hs['rows_inserted']:,}, updated={hs['rows_updated']:,}, "
                f"deleted={hs['rows_deleted']:,}, unchanged={hs['rows_unchanged']:,}"
            )

        fact_rows_by_file = _sync_manifest_fact_rows(
            target_file=dbt_vars.get('source_file_name'),
            target_files=dbt_vars.get('source_file_names'),
            load_batch_id=dbt_vars.get('load_batch_id'),
        )
        total_fact_rows = sum(fact_rows_by_file.values())
        for fname, cnt in fact_rows_by_file.items():
            print(f"  -> Đồng bộ manifest (FACT_LOADED): {fname} = {cnt:,} dòng")

        step.set_metrics(
            rows_out=total_fact_rows,
            details={
                'fact_rows_by_file': fact_rows_by_file,
                'hybrid_stats': hybrid_stats,
                'duration_seconds': duration,
            },
        )
        print(f"[SUCCESS] dbt FactTaxiTrip hoàn thành trong {duration}s.")

    merged_audit_files = sorted(set(files_for_audit) | set(fact_rows_by_file.keys()))
    merged_publish_files = sorted(set(files_for_publish) | set(merged_audit_files))
    return {
        'run_id': run_id,
        'batch_id': batch_id,
        'resumed_files': resumed_files,
        'files_for_transform': files_for_transform,
        'files_for_audit': merged_audit_files,
        'files_for_publish': merged_publish_files,
        'skipped': False,
        'step_skipped': False,
        'status': 'FACT_LOADED',
        'duration_seconds': duration,
        'scope_vars': dbt_vars,
        'fact_rows_by_file': fact_rows_by_file,
        'hybrid_stats': hybrid_stats,
        'dbt_output': res.stdout[-500:] if res.stdout else ''
    }
