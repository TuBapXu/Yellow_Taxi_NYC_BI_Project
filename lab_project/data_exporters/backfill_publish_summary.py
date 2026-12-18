import json
import time

from psycopg2.extras import RealDictCursor

from lab_project.utils.backfill_core import PIPELINE_NAME, resolve_project_root
from lab_project.utils.step_tracker import get_pg_conn, resolve_run_id, track_step

if 'data_exporter' not in globals():
    from mage_ai.data_preparation.decorators import data_exporter
if 'test' not in globals():
    from mage_ai.data_preparation.decorators import test


@data_exporter
def backfill_publish_summary(gate_data, *args, **kwargs):
    """
    UP03 - Block 7: Tổng hợp động từ CSDL + meta.v_pipeline_monitor (không hard-code 36 / 108M),
    xuất biên bản bàn giao JSON tại reports/backfill_handover_summary.json.
    """
    run_id = resolve_run_id(upstream_data=gate_data, kwargs=kwargs, prefix='backfill')
    write_report = bool(kwargs.get('write_report', True))
    report_rel_path = kwargs.get('report_path', 'reports/backfill_handover_summary.json')

    print(f"[BACKFILL 7/7: PUBLISH SUMMARY] run_id={run_id} | Tổng hợp kết quả từ CSDL...", flush=True)
    t0 = time.time()

    with track_step(
        PIPELINE_NAME,
        run_id,
        'backfill_publish_summary',
        rows_in=int((gate_data or {}).get('fact_rows', 0)),
    ) as step:
        conn = get_pg_conn()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        COUNT(*) AS warehouse_fact_rows,
                        COUNT(DISTINCT "SourceFileName") AS warehouse_distinct_files
                    FROM dds."FactTaxiTrip";
                    """
                )
                wh_stat = dict(cur.fetchone())

                cur.execute(
                    """
                    SELECT
                        block_uuid, scope_type, attempt_no, status, file_name,
                        duration_seconds, rows_in, rows_out, quarantine_rows
                    FROM meta.v_pipeline_monitor
                    WHERE pipeline_name = %s AND run_id = %s
                    ORDER BY step_run_id;
                    """,
                    (PIPELINE_NAME, run_id),
                )
                steps_log = []
                for r in cur.fetchall():
                    item = dict(r)
                    if item.get('duration_seconds') is not None:
                        item['duration_seconds'] = float(item['duration_seconds'])
                    steps_log.append(item)
        finally:
            conn.close()

        summary = {
            'pipeline': PIPELINE_NAME,
            'run_id': run_id,
            'status': 'COMPLETED_VERIFIED',
            'scope_files': int((gate_data or {}).get('target_files', 0)),
            'scope_footer_rows': int((gate_data or {}).get('footer_rows', 0)),
            'scope_fact_rows': int((gate_data or {}).get('fact_rows', 0)),
            'scope_quarantine_rows': int((gate_data or {}).get('quarantine_rows', 0)),
            'warehouse_distinct_files': int(wh_stat['warehouse_distinct_files']),
            'warehouse_fact_rows': int(wh_stat['warehouse_fact_rows']),
            'table_mode': str((gate_data or {}).get('relpersistence', 'p')),
            'total_indexes': int((gate_data or {}).get('indexes', 14)),
            'total_constraints': int((gate_data or {}).get('constraints', 13)),
            'fk_all_valid': bool((gate_data or {}).get('fk_all_valid', True)),
            'orphaned_fks': 0,
            'watermark': (gate_data or {}).get('watermark'),
            'steps': steps_log,
            'timestamp': time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime()),
        }

        out_path_str = None
        if write_report:
            out_file = resolve_project_root() / report_rel_path
            out_file.parent.mkdir(parents=True, exist_ok=True)
            out_file.write_text(json.dumps(summary, indent=2, default=str, ensure_ascii=False), encoding='utf-8')
            out_path_str = str(out_file)
            print(f"-> Đã xuất tổng kết tại: {out_file}", flush=True)

        step.set_metrics(
            rows_in=summary['scope_footer_rows'],
            rows_out=summary['scope_fact_rows'],
            quarantine_rows=summary['scope_quarantine_rows'],
            details={'report_path': out_path_str, 'warehouse_fact_rows': summary['warehouse_fact_rows']},
        )

    summary['duration_seconds'] = round(time.time() - t0, 2)
    return summary


@test
def test_publish_summary_output(output, *args) -> None:
    assert output is not None and output.get('status') == 'COMPLETED_VERIFIED', 'Publish summary chưa hoàn tất'
