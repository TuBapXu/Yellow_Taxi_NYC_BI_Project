import time

from lab_project.utils.backfill_core import PIPELINE_NAME, prepare_safe_bulk_mode
from lab_project.utils.step_tracker import get_pg_conn, resolve_run_id, track_step

if 'transformer' not in globals():
    from mage_ai.data_preparation.decorators import transformer
if 'test' not in globals():
    from mage_ai.data_preparation.decorators import test


@transformer
def backfill_prepare_bulk(plan_data, *args, **kwargs):
    """
    UP03 - Block 3: Kích hoạt Safe-LOGGED Bulk Mode (tạm gỡ PK, 2 Indexes thiết yếu & 11 FKs).
    - Nếu toàn bộ tệp trong plan đã nạp đủ (to_load rỗng) hoặc skip_index_drop=True:
      tự động ghi SKIPPED vào meta.pipeline_step_run, không gỡ index/FK vô ích.
    - Luôn giữ dds."FactTaxiTrip" ở chế độ LOGGED (Crash-Safe), chỉ staging là UNLOGGED.
    """
    run_id = resolve_run_id(upstream_data=plan_data, kwargs=kwargs, prefix='backfill')
    to_load = list((plan_data or {}).get('to_load', []))
    skip_index_drop = bool(kwargs.get('skip_index_drop', False))

    print(
        f"[BACKFILL 3/8: DROP INDEX/FK] run_id={run_id} | to_load={len(to_load)} | "
        f"skip_index_drop={skip_index_drop}",
        flush=True,
    )
    t0 = time.time()

    bulk_mode_activated = False
    prep_details = {}

    with track_step(
        PIPELINE_NAME,
        run_id,
        'backfill_prepare_bulk',
        rows_in=int((plan_data or {}).get('rows_to_load', 0)),
    ) as step:
        if not to_load:
            step.mark_skipped('ALL_FILES_ALREADY_LOADED', {'to_load_count': 0})
            print("-> [SKIP] Không có tệp mới cần nạp, giữ nguyên toàn bộ PK/Index/FK.", flush=True)
        elif skip_index_drop:
            step.mark_skipped('SKIP_INDEX_DROP_ENABLED', {'to_load_count': len(to_load)})
            print("-> [SKIP] skip_index_drop=True, giữ nguyên PK/Index/FK.", flush=True)
        else:
            conn = get_pg_conn()
            try:
                prep_details = prepare_safe_bulk_mode(conn)
            finally:
                conn.close()
            bulk_mode_activated = True
            step.set_metrics(details=prep_details)

    duration = round(time.time() - t0, 2)
    return {
        'run_id': run_id,
        'bulk_mode_activated': bulk_mode_activated,
        'bulk_prep': prep_details,
        'plan': plan_data,
        'duration_seconds': duration,
    }


@test
def test_prepare_bulk_output(output, *args) -> None:
    assert output is not None and 'bulk_mode_activated' in output, 'Thiếu trạng thái bulk_mode_activated'
