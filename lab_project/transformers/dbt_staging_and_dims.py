import time
import subprocess
from contextlib import nullcontext
from pathlib import Path

from lab_project.utils.step_tracker import get_pg_conn, resolve_run_id, track_step

if 'transformer' not in globals():
    from mage_ai.data_preparation.decorators import transformer
if 'test' not in globals():
    from mage_ai.data_preparation.decorators import test


def _extract_export_upstream(args) -> dict:
    """Extract export_parquet_chunks output dict even when multiple upstream blocks pass args."""
    merged = {}
    for arg in args:
        if isinstance(arg, dict):
            if any(
                k in arg
                for k in ('staged_files', 'batch_id', 'skipped', 'files_for_transform', 'files_for_publish')
            ):
                merged.update(arg)
            elif 'run_id' in arg and 'run_id' not in merged:
                merged['run_id'] = arg['run_id']
    return merged


def _ensure_mapping_seeds(dbt_dir: Path) -> bool:
    """Ensure required mapping seed tables exist in staging schema on fresh databases."""
    conn = get_pg_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT to_regclass('staging.seed_vendor_mapping'),
                       to_regclass('staging.seed_rate_code_mapping')
                """
            )
            vendor_seed, rate_seed = cur.fetchone()
    finally:
        conn.close()

    if vendor_seed is not None and rate_seed is not None:
        return False

    print("[INIT] Chưa có bảng seed mapping trong staging -> chạy dbt seed...")
    seed_cmd = ['dbt', 'seed', '--select', 'seed_vendor_mapping', 'seed_rate_code_mapping']
    seed_res = subprocess.run(seed_cmd, cwd=dbt_dir, capture_output=True, text=True, close_fds=True)
    if seed_res.returncode != 0:
        print("[ERROR] dbt seed mapping thất bại:")
        print(seed_res.stderr or seed_res.stdout)
        raise RuntimeError(f"dbt seed mapping failed with exit code {seed_res.returncode}")
    return True


@transformer
def dbt_staging_and_dims(*args, **kwargs):
    """
    Task T03 + UP04/UP05+: Transformer thực thi biến đổi dbt cho tầng Staging và 8 Dimension Tables.
    - Hỗ trợ Stage-Level Checkpoint Resume: tự động bỏ qua khi toàn bộ tệp đợt chạy đã vượt mốc FACT_LOADED / AUDITED.
    - staging.stg_yellow_trips, stg_yellow_trips_rejects, stg_trips_flagged (đọc rule động meta.dq_rule_config)
    - dds.DimDate, DimTime, DimZone, DimVendor, DimPaymentType, DimRateCode, DimPassengerGroup, DimDistanceBand
    """
    upstream = _extract_export_upstream(args)
    if kwargs.get('run_id'):
        run_id = str(kwargs['run_id'])
    elif upstream.get('run_id'):
        run_id = str(upstream['run_id'])
    else:
        run_id = resolve_run_id(kwargs=kwargs, prefix='master')

    batch_id = kwargs.get('load_batch_id') or upstream.get('batch_id')
    staged_files = list(upstream.get('staged_files') or [])
    resumed_files = dict(upstream.get('resumed_files') or {})
    has_resume_contract = 'files_for_transform' in upstream
    files_for_transform = (
        list(upstream.get('files_for_transform') or [])
        if has_resume_contract
        else ([] if upstream.get('skipped') is True else list(staged_files))
    )
    files_for_audit = (
        list(upstream.get('files_for_audit') or [])
        if 'files_for_audit' in upstream
        else list(files_for_transform)
    )
    files_for_publish = (
        list(upstream.get('files_for_publish') or [])
        if 'files_for_publish' in upstream
        else list(files_for_audit)
    )

    pipeline_name = str(kwargs.get('pipeline_name', 'master_etl_pipeline'))
    track_step_run = bool(kwargs.get('track_step_run', True))

    root = Path(__file__).resolve().parents[2] if '__file__' in globals() else (Path('/home/src') if Path('/home/src/lab_project').exists() else Path.cwd())
    dbt_dir = root / 'dbt_project'

    step_cm = (
        track_step(
            pipeline_name,
            run_id,
            'dbt_staging_and_dims',
            batch_id=batch_id,
            details={
                'staged_files': staged_files,
                'files_for_transform': files_for_transform,
                'resumed_files': resumed_files,
            },
        )
        if track_step_run
        else nullcontext(None)
    )

    with step_cm as step:
        if upstream.get('skipped') is True:
            if step is not None:
                step.mark_skipped('NO_NEW_FILES_STAGED')
            print("[SKIP] Không có tệp mới ở staging -> bỏ qua dbt_staging_and_dims.")
            return {
                'run_id': run_id,
                'batch_id': batch_id,
                'staged_files': [],
                'resumed_files': resumed_files,
                'files_for_transform': [],
                'files_for_audit': [],
                'files_for_publish': [],
                'skipped': True,
                'step_skipped': True,
                'status': 'SKIPPED',
                'duration_seconds': 0.0,
                'dbt_output': '',
            }

        if has_resume_contract and len(files_for_transform) == 0:
            if step is not None:
                step.mark_skipped(
                    'RESUMED_PAST_STAGING_AND_DIMS',
                    details={
                        'files_for_audit': files_for_audit,
                        'files_for_publish': files_for_publish,
                        'resumed_files': resumed_files,
                    },
                )
            print(
                f"[RESUME SKIP] Toàn bộ tệp đã vượt mốc FACT_LOADED/AUDITED -> bỏ qua dbt_staging_and_dims "
                f"(files_for_audit={files_for_audit}, files_for_publish={files_for_publish})."
            )
            return {
                'run_id': run_id,
                'batch_id': batch_id,
                'staged_files': staged_files,
                'resumed_files': resumed_files,
                'files_for_transform': [],
                'files_for_audit': files_for_audit,
                'files_for_publish': files_for_publish,
                'skipped': False,
                'step_skipped': True,
                'status': 'SKIPPED',
                'duration_seconds': 0.0,
                'dbt_output': '',
            }

        t0 = time.time()
        seeded = _ensure_mapping_seeds(dbt_dir)
        print("[START] Đang chạy dbt cho Staging và 8 Dimensions (6 MERGE tại chỗ + 2 APPEND dòng mới)...")
        cmd = ['dbt', 'run', '--select', 'staging', 'marts.dims', '--threads', '1']
        res = subprocess.run(cmd, cwd=dbt_dir, capture_output=True, text=True, close_fds=True)
        duration = round(time.time() - t0, 2)

        if res.returncode != 0:
            print("[ERROR] dbt staging & dims thất bại:")
            print(res.stderr or res.stdout)
            raise RuntimeError(f"dbt run staging/dims failed with exit code {res.returncode}")

        # Cập nhật thống kê planner cho 8 bảng Dim (<0.1s) để tránh Nested Loop khi join 11-FK vào Fact
        conn = get_pg_conn()
        try:
            with conn.cursor() as cur:
                for dim_tbl in (
                    'DimDate', 'DimTime', 'DimZone', 'DimVendor',
                    'DimPaymentType', 'DimRateCode', 'DimPassengerGroup', 'DimDistanceBand',
                ):
                    cur.execute(f'ANALYZE dds."{dim_tbl}";')
            conn.commit()
        finally:
            conn.close()

        if step is not None:
            step.set_metrics(
                details={
                    'staged_files': staged_files,
                    'files_for_transform': files_for_transform,
                    'resumed_files': resumed_files,
                    'auto_seeded': seeded,
                    'dim_strategy': 'incremental_merge_and_append',
                    'duration_seconds': duration,
                }
            )
        print(f"[SUCCESS] dbt staging & 8 dims hoàn thành trong {duration}s.")

    return {
        'run_id': run_id,
        'batch_id': batch_id,
        'staged_files': staged_files,
        'resumed_files': resumed_files,
        'files_for_transform': files_for_transform,
        'files_for_audit': files_for_audit,
        'files_for_publish': files_for_publish,
        'skipped': False,
        'step_skipped': False,
        'status': 'SUCCESS',
        'duration_seconds': duration,
        'dbt_output': res.stdout[-500:] if res.stdout else ''
    }
