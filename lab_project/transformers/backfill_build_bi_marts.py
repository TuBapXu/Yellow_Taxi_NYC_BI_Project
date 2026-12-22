from lab_project.utils.backfill_core import PIPELINE_NAME
from lab_project.utils.mart_builder import build_and_test_bi_marts
from lab_project.utils.step_tracker import resolve_run_id, track_step

if 'transformer' not in globals():
    from mage_ai.data_preparation.decorators import transformer
if 'test' not in globals():
    from mage_ai.data_preparation.decorators import test


@transformer
def backfill_build_bi_marts(gate_data, *args, **kwargs):
    """
    Block 7/8 của initial_backfill_pipeline:
    Dựng toàn bộ tầng BI Pre-Aggregation Mart (5 dim + A1..A7) ở chế độ full-refresh
    và chạy toàn bộ dbt test tag:bi_mart đối soát khớp 100% với dds."FactTaxiTrip".
    """
    run_id = resolve_run_id(upstream_data=gate_data, kwargs=kwargs, prefix='backfill')
    print(f"[BACKFILL 7/8: BUILD BI MARTS] run_id={run_id} | Full-refresh schema mart...", flush=True)

    with track_step(
        PIPELINE_NAME,
        run_id,
        'backfill_build_bi_marts',
        rows_in=int((gate_data or {}).get('fact_rows', 0)),
    ) as step:
        mart_info = build_and_test_bi_marts(full_refresh=True)
        step.set_metrics(
            rows_in=int((gate_data or {}).get('fact_rows', 0)),
            rows_out=int(mart_info['row_counts'].get('agg_trip_daily', 0)),
            details=mart_info,
        )

    out = dict(gate_data or {})
    out['mart'] = mart_info
    return out


@test
def test_backfill_mart_output(output, *args) -> None:
    assert output is not None and (output.get('mart') or {}).get('mart_tests_passed') is True, (
        'Build/test tầng BI mart chưa đạt PASS'
    )
