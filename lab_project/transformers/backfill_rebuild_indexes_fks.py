import time

from lab_project.utils.backfill_core import (
    PIPELINE_NAME,
    inspect_fact_physical_state,
    restore_fact_indexes_and_fks,
)
from lab_project.utils.step_tracker import get_pg_conn, resolve_run_id, track_step

if 'transformer' not in globals():
    from mage_ai.data_preparation.decorators import transformer
if 'test' not in globals():
    from mage_ai.data_preparation.decorators import test


@transformer
def backfill_rebuild_indexes_fks(exec_data, *args, **kwargs):
    """
    UP03 - Block 5: Khôi phục PK, 2 B-Tree Indexes thiết yếu, 11 FKs & ANALYZE Fact.
    (Đã tinh gọn bỏ uq_fact_source_lineage và 10 index cardinality thấp khi BI đọc qua tầng mart.)
    - Tự kiểm tra trạng thái vật lý thực tế của dds."FactTaxiTrip":
      + Nếu bulk mode không chạy VÀ bảng đã LOGGED đủ 3 indexes + 12 constraints hợp lệ -> ghi SKIPPED (< 0.1s).
      + Nếu bulk mode đã chạy HOẶC phát hiện thiếu/thừa constraint/index/temp index từ lần crash hoặc bản cũ
        -> tự động khôi phục & tinh gọn từng bước (mỗi lệnh COMMIT riêng để đảm bảo an toàn khi Resume).
    """
    run_id = resolve_run_id(upstream_data=exec_data, kwargs=kwargs, prefix='backfill')
    bulk_mode_activated = bool((exec_data or {}).get('bulk_mode_activated', False))

    print(
        f"[BACKFILL 5/7: REBUILD INDEX/FK] run_id={run_id} | "
        f"bulk_mode_activated={bulk_mode_activated}",
        flush=True,
    )
    t0 = time.time()
    restore_info = {}

    with track_step(
        PIPELINE_NAME,
        run_id,
        'backfill_rebuild_indexes_fks',
        rows_in=int((exec_data or {}).get('loaded_fact_rows', 0)),
        details={'bulk_mode_activated': bulk_mode_activated},
    ) as step:
        conn = get_pg_conn()
        try:
            phys_before = inspect_fact_physical_state(conn)
            if not bulk_mode_activated and phys_before['is_fully_restored']:
                step.mark_skipped(
                    'ALREADY_LOGGED_WITH_FULL_INDEXES_AND_FKS',
                    {'physical_state': phys_before},
                )
                print(
                    "-> [SKIP] FactTaxiTrip đã ở chế độ LOGGED với đủ 3 indexes thiết yếu & 11 FKs hợp lệ.",
                    flush=True,
                )
                rebuilt = False
                phys_after = phys_before
            else:
                if not bulk_mode_activated:
                    print(
                        f"-> [AUTO-HEAL] Phát hiện thiếu ràng buộc/chỉ mục từ phiên trước ({phys_before}); tiến hành khôi phục...",
                        flush=True,
                    )
                restore_info = restore_fact_indexes_and_fks(conn)
                phys_after = inspect_fact_physical_state(conn)
                rebuilt = True
                step.set_metrics(
                    details={
                        'rebuilt': True,
                        'auto_healed': not bulk_mode_activated,
                        'steps_executed': restore_info.get('steps_executed', 0),
                        'step_timings': restore_info.get('step_timings', {}),
                        'physical_state_after': phys_after,
                    }
                )
        finally:
            conn.close()

    duration = round(time.time() - t0, 2)
    return {
        'run_id': run_id,
        'rebuilt': rebuilt,
        'restore_info': restore_info,
        'physical_state': phys_after,
        'all_file_names': list((exec_data or {}).get('all_file_names', [])),
        'loaded_count': int((exec_data or {}).get('loaded_count', 0)),
        'skipped_count': int((exec_data or {}).get('skipped_count', 0)),
        'duration_seconds': duration,
    }


@test
def test_rebuild_output(output, *args) -> None:
    phys = (output or {}).get('physical_state', {})
    assert phys.get('is_fully_restored') is True, f"FactTaxiTrip chưa khôi phục đầy đủ: {phys}"
