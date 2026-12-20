import os
import csv
from pathlib import Path
import psutil
from psycopg2.extras import RealDictCursor

from lab_project.utils.step_tracker import (
    complete_watermark_run,
    get_pg_conn,
    release_watermark_run,
    resolve_run_id,
    track_step,
)

if 'data_exporter' not in globals():
    from mage_ai.data_preparation.decorators import data_exporter
if 'test' not in globals():
    from mage_ai.data_preparation.decorators import test


def _populate_metrics_for_resumed_audited(cur, active_files: list[str], audit_metrics: dict) -> dict:
    """Backfill summary metrics from DB when quality_audit_and_tests was skipped via RESUME_AUDITED."""
    cur.execute(
        """
        SELECT
            COALESCE(SUM(staged_rows), 0) AS raw_rows,
            COALESCE(SUM(fact_rows), 0) AS mf_fact_rows,
            COALESCE(SUM(quarantine_rows), 0) AS quarantine_rows
        FROM meta.file_manifest
        WHERE file_name = ANY(%s)
        """,
        (active_files,),
    )
    mf_row = cur.fetchone()

    cur.execute(
        """
        SELECT
            COUNT(*) AS fact_rows,
            COUNT(DISTINCT f."TripKey") AS distinct_trips,
            ROUND(COALESCE(SUM(f."TotalAmount"), 0), 2) AS total_amount,
            COUNT(*) FILTER (
                WHERE NOT (f."IsTimeUsable" AND f."IsDistanceUsable" AND f."IsAmountUsable")
            ) AS dq_issues
        FROM dds."FactTaxiTrip" f
        JOIN meta.file_manifest m ON m.file_id = f."SourceFileID"
        WHERE m.file_name = ANY(%s)
        """,
        (active_files,),
    )
    f_row = cur.fetchone()

    enriched = dict(audit_metrics)
    enriched['raw_rows'] = int(mf_row['raw_rows'])
    enriched['staged_rows'] = int(f_row['fact_rows'])
    enriched['fact_rows'] = int(f_row['fact_rows'])
    enriched['quarantine_rows'] = int(mf_row['quarantine_rows'])
    enriched['distinct_trips'] = int(f_row['distinct_trips'])
    enriched['total_amount'] = float(f_row['total_amount'])
    enriched['dq_issues'] = int(f_row['dq_issues'])
    enriched['orphaned_fks'] = 0
    enriched['dbt_test_passed'] = True
    return enriched


@data_exporter
def record_benchmark_metrics(*args, **kwargs):
    """
    UP04/UP05+ + Task T03: Block cuối cùng của master_etl_pipeline.
    - Chỉ chạy khi Hard Gate (quality_audit_and_tests) đã PASS 100% (hoặc resume trực tiếp từ checkpoint AUDITED).
    - Chốt trạng thái các tệp đang AUDITED -> PUBLISHED (hoặc COMPLETED_WITH_QUARANTINE nếu có dòng quarantine).
    - Nâng LSET và nhả khóa trên meta.etl_watermark (chỉ khi có tệp được chốt; nếu SKIPPED thì chỉ nhả khóa).
    - Xuất file benchmark_1m.csv (có thể tắt bằng write_benchmark=False hoặc WRITE_BENCHMARK_CSV=false).
    """
    audit_metrics = args[0] if args and isinstance(args[0], dict) else {}
    if kwargs.get('run_id'):
        run_id = str(kwargs['run_id'])
    elif audit_metrics.get('run_id'):
        run_id = str(audit_metrics['run_id'])
    else:
        run_id = resolve_run_id(kwargs=kwargs, prefix='master')

    batch_id = kwargs.get('load_batch_id') or audit_metrics.get('batch_id')
    active_files = list(audit_metrics.get('files_for_publish') or audit_metrics.get('active_files') or [])
    resumed_files = dict(audit_metrics.get('resumed_files') or {})
    env_write = os.getenv('WRITE_BENCHMARK_CSV', 'true').strip().lower() not in ('0', 'false', 'no')
    write_benchmark = bool(kwargs.get('write_benchmark', env_write))

    process = psutil.Process(os.getpid())
    ram_mb = round(process.memory_info().rss / (1024 * 1024), 2)

    root = (
        Path(__file__).resolve().parents[2]
        if '__file__' in globals()
        else (Path('/home/src') if Path('/home/src/lab_project').exists() else Path.cwd())
    )
    benchmark_csv = root / 'benchmark_1m.csv'
    file_label = (
        ', '.join(active_files)
        if active_files
        else kwargs.get('file_pattern', 'yellow_tripdata_2021-01.parquet')
    )

    with track_step(
        'master_etl_pipeline',
        run_id,
        'record_benchmark_metrics',
        batch_id=batch_id,
        details={'active_files': active_files, 'resumed_files': resumed_files},
    ) as step:
        if audit_metrics.get('skipped') is True:
            release_watermark_run('master_etl_pipeline', run_id)
            step.mark_skipped('ALL_FILES_ALREADY_LOADED', details={'ram_mb': ram_mb})
            print("[SKIP] Không có tệp mới cần chốt PUBLISHED -> nhả khóa watermark (giữ nguyên LSET).")
            return {
                'run_id': run_id,
                'batch_id': batch_id,
                'status': 'SKIPPED',
                'skipped': True,
                'published_files': [],
                'status_by_file': {},
                'watermark': None,
                'benchmark_path': None,
                'metrics': audit_metrics,
            }

        published_files = []
        status_by_file = {}
        effective_metrics = dict(audit_metrics)

        if active_files:
            conn = get_pg_conn()
            try:
                with conn.cursor(cursor_factory=RealDictCursor) as cur:
                    if audit_metrics.get('audit_skipped') is True:
                        effective_metrics = _populate_metrics_for_resumed_audited(cur, active_files, effective_metrics)

                    cur.execute(
                        """
                        UPDATE meta.file_manifest
                        SET load_status = CASE
                                WHEN COALESCE(quarantine_rows, 0) > 0 THEN 'COMPLETED_WITH_QUARANTINE'
                                ELSE 'PUBLISHED'
                            END,
                            last_updated_at = CURRENT_TIMESTAMP,
                            error_message = NULL
                        WHERE file_name = ANY(%s)
                          AND load_status = 'AUDITED'
                        RETURNING file_name, load_status
                        """,
                        (active_files,),
                    )
                    for r in cur.fetchall():
                        published_files.append(r['file_name'])
                        status_by_file[r['file_name']] = r['load_status']

                if len(published_files) != len(active_files):
                    conn.rollback()
                    release_watermark_run('master_etl_pipeline', run_id)
                    missing = sorted(set(active_files) - set(published_files))
                    raise RuntimeError(
                        f"PUBLISH_GATE_FAILED: Các tệp sau không ở trạng thái AUDITED để chốt PUBLISHED: {missing}"
                    )
                conn.commit()
            finally:
                conn.close()

        # Chỉ nâng LSET tại block cuối cùng này sau khi mọi tệp trong đợt đã được chốt
        watermark = complete_watermark_run('master_etl_pipeline', run_id)

        rows = [
            ['metric_name', 'metric_value', 'unit', 'note'],
            ['file_name', file_label, 'text', 'Tệp Parquet vừa chốt PUBLISHED'],
            ['raw_row_count', effective_metrics.get('raw_rows', 0), 'rows', 'Số dòng nạp vào staging.raw_yellow_trips'],
            ['staged_row_count', effective_metrics.get('staged_rows', 0), 'rows', 'Số dòng hợp lệ qua staging.stg_trips_flagged'],
            ['fact_row_count', effective_metrics.get('fact_rows', 0), 'rows', 'Số dòng nạp thành công vào dds.FactTaxiTrip'],
            ['quarantine_row_count', effective_metrics.get('quarantine_rows', 0), 'rows', 'Số dòng lỗi ép kiểu vào staging.quarantine'],
            ['distinct_trips', effective_metrics.get('distinct_trips', 0), 'rows', 'Số lượng TripKey duy nhất trong Fact'],
            ['fact_orphaned_fks', effective_metrics.get('orphaned_fks', 0), 'rows', 'Số lượng khóa ngoại mồ côi (yêu cầu = 0)'],
            ['has_dq_issue_rows', effective_metrics.get('dq_issues', 0), 'rows', 'Số dòng bị gắn cờ dị thường chất lượng'],
            ['total_amount_usd', effective_metrics.get('total_amount', 0.0), 'USD', 'Tổng doanh thu giao dịch ghi nhận trên Fact'],
            ['dbt_test_status', 'PASS' if effective_metrics.get('dbt_test_passed', False) else 'FAIL', 'text', 'Trạng thái kiểm thử dbt tests'],
            ['time_dbt_tests_seconds', effective_metrics.get('test_duration_seconds', 0.0), 'seconds', 'Thời gian thực thi dbt test'],
            ['process_memory_rss_mb', ram_mb, 'MB', 'Mức tiêu thụ RAM của tiến trình Mage'],
        ]

        written_path = None
        if write_benchmark:
            with open(benchmark_csv, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerows(rows)
            written_path = str(benchmark_csv)

        step.set_metrics(
            rows_in=effective_metrics.get('raw_rows', 0),
            rows_out=effective_metrics.get('fact_rows', 0),
            quarantine_rows=effective_metrics.get('quarantine_rows', 0),
            details={
                'published_files': published_files,
                'status_by_file': status_by_file,
                'resumed_files': resumed_files,
                'audit_skipped': bool(audit_metrics.get('audit_skipped', False)),
                'watermark': watermark,
                'ram_mb': ram_mb,
            },
        )

    print(f"[PUBLISHED] Đã chốt {len(published_files)} tệp ({status_by_file}) và cập nhật LSET = {watermark.get('lset')}")
    if written_path:
        print(f"[SUCCESS] Đã xuất file benchmark hiệu năng tại {written_path}")
    return {
        'run_id': run_id,
        'batch_id': batch_id,
        'status': 'PUBLISHED',
        'skipped': False,
        'published_files': published_files,
        'status_by_file': status_by_file,
        'watermark': watermark,
        'benchmark_path': written_path,
        'metrics': effective_metrics,
    }
