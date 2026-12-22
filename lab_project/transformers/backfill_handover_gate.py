import time

from lab_project.utils.backfill_core import PIPELINE_NAME, verify_handover_gate
from lab_project.utils.step_tracker import (
    complete_watermark_run,
    get_pg_conn,
    release_watermark_run,
    resolve_run_id,
    track_step,
)

if 'transformer' not in globals():
    from mage_ai.data_preparation.decorators import transformer
if 'test' not in globals():
    from mage_ai.data_preparation.decorators import test


@transformer
def backfill_handover_gate(rebuild_data, *args, **kwargs):
    """
    UP03 - Block 6: Handover Verification Gate động (KHÔNG hard-code 36 file / 108.870.632 dòng).
    Kiểm tra 5 tiêu chí trên tập tệp mục tiêu của phiên chạy:
      1. relpersistence = 'p' (LOGGED)
      2. Đủ 3 B-Tree Indexes thiết yếu (1 PK + PickupDateKey + PickupZoneKey; không còn index tạm/cũ)
      3. Đủ 12 Constraints hợp lệ (1 PK, 11 FKs convalidated=true -> 0 Orphan FKs)
      4. Từng file đối soát khớp 100%: Fact + Quarantine == Footer total_rows
      5. Niêm phong trạng thái file -> PUBLISHED / COMPLETED_WITH_QUARANTINE và chốt LSET trên meta.etl_watermark
    """
    run_id = resolve_run_id(upstream_data=rebuild_data, kwargs=kwargs, prefix='backfill')
    all_file_names = list((rebuild_data or {}).get('all_file_names', []))
    allow_quarantine = bool(kwargs.get('allow_quarantine', True))

    print(
        f"[BACKFILL 6/8: HANDOVER GATE] run_id={run_id} | Kiểm chứng {len(all_file_names)} tệp...",
        flush=True,
    )
    t0 = time.time()

    with track_step(
        PIPELINE_NAME,
        run_id,
        'backfill_handover_gate',
        details={'target_file_count': len(all_file_names), 'allow_quarantine': allow_quarantine},
    ) as step:
        conn = get_pg_conn()
        try:
            gate = verify_handover_gate(conn, all_file_names, allow_quarantine=allow_quarantine)
        except Exception:
            release_watermark_run(PIPELINE_NAME, run_id)
            raise
        finally:
            conn.close()

        watermark = complete_watermark_run(PIPELINE_NAME, run_id)
        step.set_metrics(
            rows_in=gate['footer_rows'],
            rows_out=gate['fact_rows'],
            quarantine_rows=gate['quarantine_rows'],
            details={
                'gate_status': gate['gate_status'],
                'relpersistence': gate['relpersistence'],
                'indexes': gate['indexes'],
                'constraints': gate['constraints'],
                'fk_count': gate['fk_count'],
                'fk_all_valid': gate['fk_all_valid'],
                'target_files': gate['target_files'],
                'watermark_lset': watermark.get('lset'),
            },
        )

    duration = round(time.time() - t0, 2)
    print(
        f"-> [HANDOVER GATE PASS 100%] {gate['target_files']} file | "
        f"Footer={gate['footer_rows']:,} == Fact({gate['fact_rows']:,}) + Quarantine({gate['quarantine_rows']:,}) | "
        f"LOGGED, {gate['indexes']} Indexes, {gate['fk_count']} FKs hợp lệ ({duration}s).",
        flush=True,
    )
    return {
        'run_id': run_id,
        'gate_status': gate['gate_status'],
        'relpersistence': gate['relpersistence'],
        'indexes': gate['indexes'],
        'constraints': gate['constraints'],
        'fk_count': gate['fk_count'],
        'fk_all_valid': gate['fk_all_valid'],
        'target_files': gate['target_files'],
        'all_file_names': all_file_names,
        'footer_rows': gate['footer_rows'],
        'fact_rows': gate['fact_rows'],
        'quarantine_rows': gate['quarantine_rows'],
        'watermark': watermark,
        'duration_seconds': duration,
    }


@test
def test_handover_gate_output(output, *args) -> None:
    assert output is not None and output.get('gate_status') == 'PASS', 'Handover Gate chưa đạt PASS'
