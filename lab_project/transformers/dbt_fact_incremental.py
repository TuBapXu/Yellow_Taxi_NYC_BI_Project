import json
import os
import subprocess
import time
from pathlib import Path

import psycopg2

from lab_project.utils.step_tracker import resolve_run_id, track_step

if 'transformer' not in globals():
    from mage_ai.data_preparation.decorators import transformer
if 'test' not in globals():
    from mage_ai.data_preparation.decorators import test


def _resolve_scope_vars(kwargs: dict, upstream_data: dict | None = None) -> dict:
    dbt_vars = {}
    target_file = kwargs.get('target_file') or kwargs.get('source_file_name')
    if not target_file:
        fp = kwargs.get('file_pattern')
        if isinstance(fp, str) and fp and not any(ch in fp for ch in '*?['):
            target_file = fp
    if target_file:
        dbt_vars['source_file_name'] = str(target_file)
    load_batch_id = kwargs.get('load_batch_id')
    if not load_batch_id and not target_file and isinstance(upstream_data, dict):
        load_batch_id = upstream_data.get('batch_id')
    if load_batch_id:
        dbt_vars['load_batch_id'] = str(load_batch_id)
    return dbt_vars


def _sync_manifest_fact_rows(target_file=None, load_batch_id=None) -> dict:
    """
    UP04: Đồng bộ meta.file_manifest.fact_rows từ dds.FactTaxiTrip
    và chuyển load_status sang 'FACT_LOADED' cho các file vừa nạp.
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
                cur.execute(
                    'SELECT COUNT(*) FROM dds."FactTaxiTrip" WHERE "SourceFileName" = %s',
                    (fname,)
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
    UP04 + Task T03: Transformer nạp dbt Incremental vào bảng dds."FactTaxiTrip".
    - 11 Role-playing FKs, 13 Measures & 7 DQ Flags
    - Chiến lược delete+insert theo TripKey đảm bảo tính Idempotent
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

    root = (
        Path(__file__).resolve().parents[2]
        if '__file__' in globals()
        else (Path('/home/src') if Path('/home/src/lab_project').exists() else Path.cwd())
    )
    dbt_dir = root / 'dbt_project'

    dbt_vars = _resolve_scope_vars(kwargs, upstream_data=upstream_data)
    cmd = ['dbt', 'run', '--select', 'FactTaxiTrip']
    if dbt_vars:
        cmd.extend(['--vars', json.dumps(dbt_vars)])

    with track_step(
        'master_etl_pipeline',
        run_id,
        'dbt_fact_incremental',
        batch_id=batch_id,
        details={'scope_vars': dbt_vars},
    ) as step:
        if upstream_data.get('skipped') is True:
            step.mark_skipped('NO_NEW_FILES_STAGED')
            print("[SKIP] Không có tệp mới ở staging -> bỏ qua dbt_fact_incremental.")
            return {
                'run_id': run_id,
                'batch_id': batch_id,
                'skipped': True,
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

        fact_rows_by_file = _sync_manifest_fact_rows(
            target_file=dbt_vars.get('source_file_name'),
            load_batch_id=dbt_vars.get('load_batch_id'),
        )
        total_fact_rows = sum(fact_rows_by_file.values())
        for fname, cnt in fact_rows_by_file.items():
            print(f"  -> Đồng bộ manifest (FACT_LOADED): {fname} = {cnt:,} dòng")

        step.set_metrics(
            rows_out=total_fact_rows,
            details={'fact_rows_by_file': fact_rows_by_file, 'duration_seconds': duration},
        )
        print(f"[SUCCESS] dbt FactTaxiTrip hoàn thành trong {duration}s.")

    return {
        'run_id': run_id,
        'batch_id': batch_id,
        'skipped': False,
        'status': 'FACT_LOADED',
        'duration_seconds': duration,
        'scope_vars': dbt_vars,
        'fact_rows_by_file': fact_rows_by_file,
        'dbt_output': res.stdout[-500:] if res.stdout else ''
    }
