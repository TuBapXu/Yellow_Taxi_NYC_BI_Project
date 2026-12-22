from lab_project.utils.mart_builder import (
    build_and_test_bi_marts,
    resolve_affected_month_keys,
)
from lab_project.utils.step_tracker import (
    release_watermark_run,
    resolve_run_id,
    track_step,
)

if 'transformer' not in globals():
    from mage_ai.data_preparation.decorators import transformer
if 'test' not in globals():
    from mage_ai.data_preparation.decorators import test


@transformer
def dbt_build_bi_marts(*args, **kwargs):
    """
    Xây & đối soát tầng BI Pre-Aggregation Mart (schema mart: 5 dim + A1..A7)
    ngay sau Hard Gate và trước khi record_benchmark_metrics chốt PUBLISHED + LSET.
    - Nếu không có tệp mới (skipped=True) -> SKIPPED.
    - Nếu có tệp mới hoặc resume từ AUDITED -> cập nhật đúng month_keys ảnh hưởng
      (A1, A2, A5, A6, A7 incremental; A3, A4 dựng lại bảng để DROPOFF chính xác 100%)
      và chạy toàn bộ dbt test tag:bi_mart.
    """
    audit_metrics = args[0] if args and isinstance(args[0], dict) else {}
    run_id = str(kwargs.get('run_id') or audit_metrics.get('run_id') or resolve_run_id(kwargs=kwargs, prefix='master'))
    batch_id = kwargs.get('load_batch_id') or audit_metrics.get('batch_id')
    active_files = list(audit_metrics.get('files_for_publish') or audit_metrics.get('active_files') or [])

    with track_step(
        'master_etl_pipeline',
        run_id,
        'dbt_build_bi_marts',
        batch_id=batch_id,
        details={'active_files': active_files},
    ) as step:
        if audit_metrics.get('skipped') is True:
            step.mark_skipped('NO_NEW_FILES_FOR_MART')
            print("[SKIP] Không có tệp mới -> bỏ qua dbt_build_bi_marts.", flush=True)
            return audit_metrics

        try:
            month_keys = resolve_affected_month_keys(active_files)
            mart_info = build_and_test_bi_marts(full_refresh=False, month_keys=month_keys)
        except Exception:
            release_watermark_run('master_etl_pipeline', run_id)
            raise

        step.set_metrics(
            rows_in=int(audit_metrics.get('fact_rows', 0)),
            rows_out=int(mart_info['row_counts'].get('agg_trip_daily', 0)),
            details=mart_info,
        )

    out = dict(audit_metrics)
    out['mart'] = mart_info
    return out


@test
def test_mart_output(output, *args) -> None:
    assert output is not None, 'dbt_build_bi_marts trả về rỗng'
    if not output.get('skipped'):
        assert (output.get('mart') or {}).get('mart_tests_passed') is True, 'Kiểm thử đối soát mart chưa PASS'
