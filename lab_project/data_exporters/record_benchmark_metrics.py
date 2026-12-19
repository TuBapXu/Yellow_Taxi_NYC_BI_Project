import os
import csv
from pathlib import Path
import psutil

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


@data_exporter
def record_benchmark_metrics(*args, **kwargs):
    """
    UP04 + UP05 + Task T03: Block cuối cùng của master_etl_pipeline.
    - Chỉ chạy khi Hard Gate (quality_audit_and_tests) đã PASS 100%.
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
    active_files = audit_metrics.get('active_files', [])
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
        details={'active_files': active_files},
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
        if active_files:
            conn = get_pg_conn()
            try:
                with conn.cursor() as cur:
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
                    for fname, final_st in cur.fetchall():
                        published_files.append(fname)
                        status_by_file[fname] = final_st
                conn.commit()
            finally:
                conn.close()

        # Chỉ nâng LSET tại block cuối cùng này
        watermark = complete_watermark_run('master_etl_pipeline', run_id)

        rows = [
            ['metric_name', 'metric_value', 'unit', 'note'],
            ['file_name', file_label, 'text', 'Tệp Parquet vừa chốt PUBLISHED'],
            ['raw_row_count', audit_metrics.get('raw_rows', 0), 'rows', 'Số dòng nạp vào staging.raw_yellow_trips'],
            ['staged_row_count', audit_metrics.get('staged_rows', 0), 'rows', 'Số dòng hợp lệ qua staging.stg_trips_flagged'],
            ['fact_row_count', audit_metrics.get('fact_rows', 0), 'rows', 'Số dòng nạp thành công vào dds.FactTaxiTrip'],
            ['quarantine_row_count', audit_metrics.get('quarantine_rows', 0), 'rows', 'Số dòng lỗi ép kiểu vào staging.quarantine'],
            ['distinct_trips', audit_metrics.get('distinct_trips', 0), 'rows', 'Số lượng TripKey duy nhất trong Fact'],
            ['fact_orphaned_fks', audit_metrics.get('orphaned_fks', 0), 'rows', 'Số lượng khóa ngoại mồ côi (yêu cầu = 0)'],
            ['has_dq_issue_rows', audit_metrics.get('dq_issues', 0), 'rows', 'Số dòng bị gắn cờ dị thường chất lượng'],
            ['total_amount_usd', audit_metrics.get('total_amount', 0.0), 'USD', 'Tổng doanh thu giao dịch ghi nhận trên Fact'],
            ['dbt_test_status', 'PASS' if audit_metrics.get('dbt_test_passed', False) else 'FAIL', 'text', 'Trạng thái kiểm thử dbt tests'],
            ['time_dbt_tests_seconds', audit_metrics.get('test_duration_seconds', 0.0), 'seconds', 'Thời gian thực thi dbt test'],
            ['process_memory_rss_mb', ram_mb, 'MB', 'Mức tiêu thụ RAM của tiến trình Mage'],
        ]

        written_path = None
        if write_benchmark:
            with open(benchmark_csv, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerows(rows)
            written_path = str(benchmark_csv)

        step.set_metrics(
            rows_in=audit_metrics.get('raw_rows', 0),
            rows_out=audit_metrics.get('fact_rows', 0),
            quarantine_rows=audit_metrics.get('quarantine_rows', 0),
            details={
                'published_files': published_files,
                'status_by_file': status_by_file,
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
        'metrics': audit_metrics,
    }
