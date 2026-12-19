import os
import subprocess
import time
from contextlib import nullcontext
from pathlib import Path

import psycopg2

from lab_project.utils.step_tracker import resolve_run_id, track_step

if 'transformer' not in globals():
    from mage_ai.data_preparation.decorators import transformer
if 'test' not in globals():
    from mage_ai.data_preparation.decorators import test


@transformer
def load_quarantine(*args, **kwargs):
    """
    Task UP02 (nbinh) + UP04/UP05: tự động đưa dòng lỗi ép kiểu của file đang ở staging vào staging.quarantine.
    - Chạy sau dbt_staging_and_dims (cần view stg_yellow_trips_rejects) và trước dbt_fact_incremental.
    - Thay thế theo từng file nên chạy lại không nhân đôi; cập nhật meta.file_manifest.quarantine_rows.
    - Có dòng lỗi thì vẫn chạy tiếp (Fact chỉ nhận dòng ép kiểu được); bước quarantine hỏng thì dừng pipeline.
    """
    upstream = args[0] if args and isinstance(args[0], dict) else {}
    if kwargs.get('run_id'):
        run_id = str(kwargs['run_id'])
    elif upstream.get('run_id'):
        run_id = str(upstream['run_id'])
    else:
        run_id = resolve_run_id(kwargs=kwargs, prefix='master')

    batch_id = kwargs.get('load_batch_id') or upstream.get('batch_id')
    staged_files = list(upstream.get('staged_files') or [])
    pipeline_name = str(kwargs.get('pipeline_name', 'master_etl_pipeline'))
    track_step_run = bool(kwargs.get('track_step_run', True))

    root = Path(__file__).resolve().parents[2] if '__file__' in globals() else (Path('/home/src') if Path('/home/src/lab_project').exists() else Path.cwd())

    step_cm = (
        track_step(
            pipeline_name,
            run_id,
            'load_quarantine',
            batch_id=batch_id,
            details={'staged_files': staged_files},
        )
        if track_step_run
        else nullcontext(None)
    )

    with step_cm as step:
        if upstream.get('skipped') is True:
            if step is not None:
                step.mark_skipped('NO_NEW_FILES_STAGED')
            print("[SKIP] Không có tệp mới ở staging -> bỏ qua load_quarantine.")
            return {
                'run_id': run_id,
                'batch_id': batch_id,
                'staged_files': [],
                'skipped': True,
                'status': 'SKIPPED',
                'duration_seconds': 0.0,
                'quarantine_rows': 0,
                'quarantine_by_file': {},
            }

        t0 = time.time()
        print("[START] Đang đưa dòng lỗi ép kiểu vào staging.quarantine...")
        cmd = ['dbt', 'run-operation', 'refresh_quarantine_for_staged_files']
        res = subprocess.run(cmd, cwd=root / 'dbt_project', capture_output=True, text=True, close_fds=True)
        duration = round(time.time() - t0, 2)

        if res.returncode != 0:
            print("[ERROR] Bước quarantine thất bại:")
            print(res.stderr or res.stdout)
            raise RuntimeError(f"dbt run-operation refresh_quarantine_for_staged_files failed with exit code {res.returncode}")

        conn = psycopg2.connect(
            host=os.getenv('POSTGRES_HOST', 'postgres'),
            port=int(os.getenv('POSTGRES_PORT', 5432)),
            dbname=os.getenv('POSTGRES_DB', 'DW_DB'),
            user=os.getenv('POSTGRES_USER', 'postgres'),
            password=os.getenv('POSTGRES_PASSWORD', 'admin123')
        )
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT f.source_file_name, COUNT(q.quarantine_id)
                    FROM (SELECT DISTINCT source_file_name FROM staging.raw_yellow_trips) f
                    LEFT JOIN staging.quarantine q USING (source_file_name)
                    GROUP BY 1 ORDER BY 1
                """)
                by_file = {name: int(rows) for name, rows in cur.fetchall()}
        finally:
            conn.close()

        total = sum(by_file.values())
        for name, rows in by_file.items():
            print(f"  -> {name}: {rows:,} dòng quarantine")
        print(f"[SUCCESS] Quarantine hoàn thành trong {duration}s: {total:,} dòng lỗi / {len(by_file)} file.")

        if step is not None:
            step.set_metrics(
                rows_out=total,
                quarantine_rows=total,
                details={'quarantine_by_file': by_file, 'duration_seconds': duration},
            )

    return {
        'run_id': run_id,
        'batch_id': batch_id,
        'staged_files': staged_files,
        'skipped': False,
        'status': 'SUCCESS',
        'duration_seconds': duration,
        'quarantine_rows': total,
        'quarantine_by_file': by_file
    }


@test
def test_quarantine_output(output, *args) -> None:
    assert output is not None and output['status'] in ('SUCCESS', 'SKIPPED'), 'Bước quarantine chưa hoàn thành'
