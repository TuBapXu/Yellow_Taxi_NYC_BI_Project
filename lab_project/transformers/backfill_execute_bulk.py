import time

from lab_project.utils.backfill_core import PIPELINE_NAME, load_single_file_bulk
from lab_project.utils.step_tracker import get_pg_conn, resolve_run_id, track_step

if 'transformer' not in globals():
    from mage_ai.data_preparation.decorators import transformer
if 'test' not in globals():
    from mage_ai.data_preparation.decorators import test


@transformer
def backfill_execute_bulk(prep_bulk_data, *args, **kwargs):
    """
    UP03 - Block 4: Vòng lặp nạp thật Safe-LOGGED Bulk cho từng tệp trong plan.to_load.
    - Bỏ hoàn toàn hard-code 36 file / 108.870.632 dòng.
    - Ghi vết đồng thời ở cấp BLOCK (tổng hợp cả vòng lặp) và cấp FILE (từng file_id)
      vào meta.pipeline_step_run để theo dõi trực quan trên meta.v_pipeline_monitor.
    - Tự gọi macro UP02 refresh_quarantine_for_staged_files khi có dòng lỗi ép kiểu.
    """
    plan_data = (prep_bulk_data or {}).get('plan', {})
    run_id = resolve_run_id(upstream_data=prep_bulk_data, kwargs=kwargs, prefix='backfill')
    to_load = list(plan_data.get('to_load', []))
    skipped = list(plan_data.get('skipped', []))
    all_file_names = list(plan_data.get('all_file_names', []))
    keep_last_staging = bool(kwargs.get('keep_last_staging', False))

    print(
        f"[BACKFILL 4/7: BULK LOAD LOOP] run_id={run_id} | "
        f"Cần nạp={len(to_load)} file | Bỏ qua={len(skipped)} file",
        flush=True,
    )
    t0 = time.time()
    loaded_results = []

    with track_step(
        PIPELINE_NAME,
        run_id,
        'backfill_execute_bulk',
        rows_in=int(plan_data.get('rows_to_load', 0)),
        details={'to_load_count': len(to_load), 'skipped_count': len(skipped)},
    ) as block_step:
        if not to_load:
            block_step.mark_skipped(
                'ALL_FILES_ALREADY_LOADED',
                {'skipped_files': [r['file_name'] for r in skipped]},
            )
            print("-> [SKIP] Tất cả tệp trong plan đã nạp đủ trước đó.", flush=True)
            action = 'SKIPPED_ALREADY_BACKFILLED'
        else:
            conn = get_pg_conn()
            try:
                total_files = len(to_load)
                for idx, rec in enumerate(to_load, start=1):
                    with track_step(
                        PIPELINE_NAME,
                        run_id,
                        'backfill_execute_bulk',
                        file_id=rec.get('file_id'),
                        rows_in=int(rec['total_rows']),
                        details={
                            'file_name': rec['file_name'],
                            'file_sha256': rec['file_sha256'],
                            'source_schema_version': rec.get('source_schema_version'),
                            'file_index': idx,
                            'total_files': total_files,
                        },
                    ) as file_step:
                        res = load_single_file_bulk(conn, rec, idx, total_files)
                        file_step.set_metrics(
                            rows_in=res['footer_rows'],
                            rows_out=res['fact_rows'],
                            quarantine_rows=res['quarantine_rows'],
                            batch_id=res.get('batch_id'),
                            details={'elapsed_seconds': res['elapsed_seconds']},
                        )
                        loaded_results.append(res)

                if not keep_last_staging:
                    with conn.cursor() as cur:
                        cur.execute('TRUNCATE TABLE staging.raw_yellow_trips;')
                    conn.commit()
            finally:
                conn.close()

            total_in = sum(r['footer_rows'] for r in loaded_results)
            total_out = sum(r['fact_rows'] for r in loaded_results)
            total_quar = sum(r['quarantine_rows'] for r in loaded_results)
            block_step.set_metrics(
                rows_in=total_in,
                rows_out=total_out,
                quarantine_rows=total_quar,
                details={
                    'loaded_files': [r['file_name'] for r in loaded_results],
                    'loaded_count': len(loaded_results),
                    'skipped_count': len(skipped),
                },
            )
            action = 'EXECUTED_SAFE_BULK_LOAD'

    duration = round(time.time() - t0, 2)
    return {
        'run_id': run_id,
        'action': action,
        'bulk_mode_activated': bool((prep_bulk_data or {}).get('bulk_mode_activated', False)),
        'all_file_names': all_file_names,
        'loaded_count': len(loaded_results),
        'skipped_count': len(skipped),
        'loaded_fact_rows': sum(r['fact_rows'] for r in loaded_results),
        'loaded_quarantine_rows': sum(r['quarantine_rows'] for r in loaded_results),
        'loaded_results': loaded_results,
        'duration_seconds': duration,
    }


@test
def test_execute_bulk_output(output, *args) -> None:
    assert output is not None and output.get('action') in (
        'SKIPPED_ALREADY_BACKFILLED',
        'EXECUTED_SAFE_BULK_LOAD',
    ), 'backfill_execute_bulk trả về trạng thái không hợp lệ'
