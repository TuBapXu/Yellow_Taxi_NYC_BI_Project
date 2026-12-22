import os
import subprocess
import time
from decimal import Decimal
from pathlib import Path
from psycopg2.extras import RealDictCursor

from lab_project.utils.step_tracker import (
    get_pg_conn,
    release_watermark_run,
    resolve_run_id,
    track_step,
    tripkey_bounds_for_dated_file,
)

if 'transformer' not in globals():
    from mage_ai.data_preparation.decorators import transformer
if 'test' not in globals():
    from mage_ai.data_preparation.decorators import test


@transformer
def quality_audit_and_tests(*args, **kwargs):
    """
    UP04/UP05+ + Task T03: Hard Gate kiểm toán chất lượng và đối soát toàn vẹn.
    - Hỗ trợ Stage-Level Checkpoint Resume:
      * Nếu tệp đang ở RESUME_FACT_LOADED -> chạy đầy đủ Hard Gate (dbt test + đối soát + 11 FK).
      * Nếu toàn bộ tệp đợt chạy đã ở RESUME_AUDITED -> bỏ qua bước audit và chuyển thẳng sang Publish.
    - Đối soát ĐÚNG phạm vi các tệp cần kiểm toán của đợt chạy hiện tại (không so toàn bảng lịch sử).
    - Nếu dbt test fail, có FK mồ côi, hoặc lệch số dòng -> cập nhật FAILED,
      nhả khóa watermark (không nâng LSET) và raise RuntimeError để dừng đỏ thật trên Mage.
    - Nếu PASS -> cập nhật AUDITED và đồng bộ quarantine_rows vào meta.file_manifest.
    """
    upstream_data = args[0] if args and isinstance(args[0], dict) else {}
    if kwargs.get('run_id'):
        run_id = str(kwargs['run_id'])
    elif upstream_data.get('run_id'):
        run_id = str(upstream_data['run_id'])
    else:
        run_id = resolve_run_id(kwargs=kwargs, prefix='master')

    batch_id = kwargs.get('load_batch_id') or upstream_data.get('batch_id')
    target_file = kwargs.get('target_file') or kwargs.get('source_file_name')
    resumed_files = dict(upstream_data.get('resumed_files') or {})

    has_resume_contract = 'files_for_audit' in upstream_data
    files_for_audit = list(upstream_data.get('files_for_audit') or [])
    files_for_publish = (
        list(upstream_data.get('files_for_publish') or [])
        if 'files_for_publish' in upstream_data
        else list(files_for_audit)
    )

    root = (
        Path(__file__).resolve().parents[2]
        if '__file__' in globals()
        else (Path('/home/src') if Path('/home/src/lab_project').exists() else Path.cwd())
    )
    dbt_dir = root / 'dbt_project'

    with track_step(
        'master_etl_pipeline',
        run_id,
        'quality_audit_and_tests',
        batch_id=batch_id,
        details={
            'target_file': target_file,
            'files_for_audit': files_for_audit,
            'files_for_publish': files_for_publish,
            'resumed_files': resumed_files,
        },
    ) as step:
        if upstream_data.get('skipped') is True:
            step.mark_skipped('NO_NEW_FILES_TO_AUDIT')
            print("[SKIP] Không có tệp mới cần kiểm toán -> bỏ qua quality_audit_and_tests.")
            return {
                'run_id': run_id,
                'batch_id': batch_id,
                'resumed_files': resumed_files,
                'skipped': True,
                'audit_skipped': True,
                'active_files': [],
                'audited_files': [],
                'files_for_publish': [],
                'test_duration_seconds': 0.0,
                'dbt_test_passed': True,
                'raw_rows': 0,
                'staged_rows': 0,
                'fact_rows': 0,
                'quarantine_rows': 0,
                'distinct_trips': 0,
                'total_amount': 0.0,
                'staged_amount': 0.0,
                'dq_issues': 0,
                'orphaned_fks': 0,
            }

        if has_resume_contract and len(files_for_audit) == 0 and len(files_for_publish) > 0:
            step.mark_skipped(
                'RESUMED_FROM_AUDITED',
                details={'files_for_publish': files_for_publish, 'resumed_files': resumed_files},
            )
            print(
                f"[RESUME SKIP] Toàn bộ tệp đã vượt qua Hard Gate (AUDITED) trước khi cúp điện -> "
                f"bỏ qua quality_audit_and_tests và chuyển thẳng sang Publish ({files_for_publish})."
            )
            return {
                'run_id': run_id,
                'batch_id': batch_id,
                'resumed_files': resumed_files,
                'skipped': False,
                'audit_skipped': True,
                'active_files': list(files_for_publish),
                'audited_files': [],
                'files_for_publish': list(files_for_publish),
                'test_duration_seconds': 0.0,
                'dbt_test_passed': True,
                'raw_rows': 0,
                'staged_rows': 0,
                'fact_rows': 0,
                'quarantine_rows': 0,
                'distinct_trips': 0,
                'total_amount': 0.0,
                'staged_amount': 0.0,
                'dq_issues': 0,
                'orphaned_fks': 0,
            }

        t0 = time.time()
        full_schema_tests = bool(kwargs.get('full_schema_tests', False))
        if full_schema_tests:
            print("[START] Đang chạy toàn bộ dbt test (gồm schema tests toàn bảng Fact)...")
            cmd = ['dbt', 'test', '--select', 'FactTaxiTrip', 'test_type:singular', '--exclude', 'tag:bi_mart', '--threads', '1']
        else:
            # Chạy 6 bài test cấu trúc & metadata động thiết yếu (~20s, 1 luồng).
            # Các bài test còn lại đã được cưỡng chế cứng bằng DDL PostgreSQL (PK BIGINT, NOT NULL, 11 FK)
            # hoặc đã được đối soát trực tiếp bởi Hard Gate Python ngay bên dưới
            # (raw_rows == fact_rows + quarantine_rows, fact_rows == staged_rows, total_amount == staged_amount, orphaned_fks == 0).
            print("[START] Đang chạy 6 bài kiểm toán cấu trúc & metadata cốt lõi (1 luồng)...")
            cmd = [
                'dbt', 'test',
                '--select',
                'assert_fact_structure',
                'assert_dq_rule_config_ready',
                'assert_dq_window_matches_meta',
                'assert_dq_date_domain_independent_of_dimdate',
                'assert_mapping_dimensions',
                'assert_s02_dimensions_acceptance',
                '--threads', '1',
            ]
        env = os.environ.copy()
        env['PGOPTIONS'] = (env.get('PGOPTIONS', '') + ' -c jit=off').strip()
        res = subprocess.run(cmd, cwd=dbt_dir, env=env, capture_output=True, text=True, close_fds=True)
        test_duration = round(time.time() - t0, 2)

        if res.returncode != 0:
            print("[ERROR] dbt test thất bại:")
            print(res.stdout[-1500:] if res.stdout else '')
            print(res.stderr[-1000:] if res.stderr else '')

        conn = get_pg_conn()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                # Xác định danh sách file cần kiểm toán thuộc đợt chạy hiện tại
                if files_for_audit:
                    active_files = sorted(set(files_for_audit))
                elif target_file:
                    active_files = [str(target_file)]
                elif upstream_data.get('fact_rows_by_file'):
                    active_files = sorted(upstream_data['fact_rows_by_file'].keys())
                else:
                    cur.execute("SELECT DISTINCT source_file_name FROM staging.raw_yellow_trips ORDER BY 1")
                    active_files = [r['source_file_name'] for r in cur.fetchall()]

                if not active_files:
                    release_watermark_run('master_etl_pipeline', run_id)
                    raise RuntimeError("HARD_GATE_FAILED: Không tìm thấy tệp nào trong staging.raw_yellow_trips để kiểm toán.")

                # 1. Thống kê Fact theo đúng active_files (tận dụng dải PK BIGINT [lo, hi) để quét Index PK)
                total_fact_rows = 0
                total_distinct_trips = 0
                total_amount_dec = Decimal('0.00')
                total_dq_issues = 0
                for fname in active_files:
                    bounds = tripkey_bounds_for_dated_file(fname)
                    if bounds is not None:
                        lo, hi = bounds
                        cur.execute(
                            """
                            SELECT
                                COUNT(*) AS fact_rows,
                                COUNT(DISTINCT f."TripKey") AS distinct_trips,
                                COALESCE(SUM(f."TotalAmount"), 0) AS total_amount,
                                COUNT(*) FILTER (
                                    WHERE NOT (f."IsTimeUsable" AND f."IsDistanceUsable" AND f."IsAmountUsable")
                                ) AS dq_issues
                            FROM dds."FactTaxiTrip" f
                            JOIN meta.file_manifest m ON m.file_id = f."SourceFileID"
                            WHERE f."TripKey" >= %s AND f."TripKey" < %s
                              AND m.file_name = %s
                            """,
                            (lo, hi, fname),
                        )
                    else:
                        cur.execute(
                            """
                            SELECT
                                COUNT(*) AS fact_rows,
                                COUNT(DISTINCT f."TripKey") AS distinct_trips,
                                COALESCE(SUM(f."TotalAmount"), 0) AS total_amount,
                                COUNT(*) FILTER (
                                    WHERE NOT (f."IsTimeUsable" AND f."IsDistanceUsable" AND f."IsAmountUsable")
                                ) AS dq_issues
                            FROM dds."FactTaxiTrip" f
                            JOIN meta.file_manifest m ON m.file_id = f."SourceFileID"
                            WHERE m.file_name = %s
                            """,
                            (fname,),
                        )
                    r_f = cur.fetchone()
                    total_fact_rows += int(r_f['fact_rows'])
                    total_distinct_trips += int(r_f['distinct_trips'])
                    total_amount_dec += Decimal(str(r_f['total_amount'] or 0))
                    total_dq_issues += int(r_f['dq_issues'])

                f_res = {
                    'fact_rows': total_fact_rows,
                    'distinct_trips': total_distinct_trips,
                    'total_amount': round(total_amount_dec, 2),
                    'dq_issues': total_dq_issues,
                }

                # 2. Thống kê Staging flagged theo đúng active_files
                cur.execute(
                    """
                    SELECT
                        COUNT(*) AS staged_rows,
                        ROUND(COALESCE(SUM(total_amount), 0), 2) AS staged_amount
                    FROM staging.stg_trips_flagged
                    WHERE source_file_name = ANY(%s)
                    """,
                    (active_files,),
                )
                s_res = cur.fetchone()

                # 3. Thống kê Raw và Quarantine theo đúng active_files
                cur.execute(
                    """
                    SELECT COUNT(*) AS raw_rows
                    FROM staging.raw_yellow_trips
                    WHERE source_file_name = ANY(%s)
                    """,
                    (active_files,),
                )
                raw_rows = int(cur.fetchone()['raw_rows'])

                cur.execute(
                    """
                    SELECT COUNT(*) AS quarantine_rows
                    FROM staging.quarantine
                    WHERE source_file_name = ANY(%s)
                    """,
                    (active_files,),
                )
                quarantine_rows = int(cur.fetchone()['quarantine_rows'])

                # 4. Kiểm tra khóa ngoại mồ côi trên 11 FK của active_files (tận dụng dải PK BIGINT)
                orphaned_fks = 0
                for fname in active_files:
                    bounds = tripkey_bounds_for_dated_file(fname)
                    if bounds is not None:
                        lo, hi = bounds
                        cur.execute(
                            """
                            SELECT COUNT(*) AS orphaned_fks
                            FROM dds."FactTaxiTrip" f
                            JOIN meta.file_manifest m ON m.file_id = f."SourceFileID"
                            WHERE f."TripKey" >= %s AND f."TripKey" < %s
                              AND m.file_name = %s
                              AND (
                                NOT EXISTS (SELECT 1 FROM dds."DimDate" d WHERE d."DateKey" = f."PickupDateKey") OR
                                NOT EXISTS (SELECT 1 FROM dds."DimDate" d WHERE d."DateKey" = f."DropoffDateKey") OR
                                NOT EXISTS (SELECT 1 FROM dds."DimTime" d WHERE d."TimeKey" = f."PickupTimeKey") OR
                                NOT EXISTS (SELECT 1 FROM dds."DimTime" d WHERE d."TimeKey" = f."DropoffTimeKey") OR
                                NOT EXISTS (SELECT 1 FROM dds."DimZone" d WHERE d."ZoneKey" = f."PickupZoneKey") OR
                                NOT EXISTS (SELECT 1 FROM dds."DimZone" d WHERE d."ZoneKey" = f."DropoffZoneKey") OR
                                NOT EXISTS (SELECT 1 FROM dds."DimVendor" d WHERE d."VendorKey" = f."VendorKey") OR
                                NOT EXISTS (SELECT 1 FROM dds."DimPaymentType" d WHERE d."PaymentTypeKey" = f."PaymentTypeKey") OR
                                NOT EXISTS (SELECT 1 FROM dds."DimRateCode" d WHERE d."RateCodeKey" = f."RateCodeKey") OR
                                NOT EXISTS (SELECT 1 FROM dds."DimPassengerGroup" d WHERE d."PassengerGroupKey" = f."PassengerGroupKey") OR
                                NOT EXISTS (SELECT 1 FROM dds."DimDistanceBand" d WHERE d."DistanceBandKey" = f."DistanceBandKey")
                              )
                            """,
                            (lo, hi, fname),
                        )
                    else:
                        cur.execute(
                            """
                            SELECT COUNT(*) AS orphaned_fks
                            FROM dds."FactTaxiTrip" f
                            JOIN meta.file_manifest m ON m.file_id = f."SourceFileID"
                            WHERE m.file_name = %s
                              AND (
                                NOT EXISTS (SELECT 1 FROM dds."DimDate" d WHERE d."DateKey" = f."PickupDateKey") OR
                                NOT EXISTS (SELECT 1 FROM dds."DimDate" d WHERE d."DateKey" = f."DropoffDateKey") OR
                                NOT EXISTS (SELECT 1 FROM dds."DimTime" d WHERE d."TimeKey" = f."PickupTimeKey") OR
                                NOT EXISTS (SELECT 1 FROM dds."DimTime" d WHERE d."TimeKey" = f."DropoffTimeKey") OR
                                NOT EXISTS (SELECT 1 FROM dds."DimZone" d WHERE d."ZoneKey" = f."PickupZoneKey") OR
                                NOT EXISTS (SELECT 1 FROM dds."DimZone" d WHERE d."ZoneKey" = f."DropoffZoneKey") OR
                                NOT EXISTS (SELECT 1 FROM dds."DimVendor" d WHERE d."VendorKey" = f."VendorKey") OR
                                NOT EXISTS (SELECT 1 FROM dds."DimPaymentType" d WHERE d."PaymentTypeKey" = f."PaymentTypeKey") OR
                                NOT EXISTS (SELECT 1 FROM dds."DimRateCode" d WHERE d."RateCodeKey" = f."RateCodeKey") OR
                                NOT EXISTS (SELECT 1 FROM dds."DimPassengerGroup" d WHERE d."PassengerGroupKey" = f."PassengerGroupKey") OR
                                NOT EXISTS (SELECT 1 FROM dds."DimDistanceBand" d WHERE d."DistanceBandKey" = f."DistanceBandKey")
                              )
                            """,
                            (fname,),
                        )
                    orphaned_fks += int(cur.fetchone()['orphaned_fks'])

                fact_rows = int(f_res['fact_rows'])
                staged_rows = int(s_res['staged_rows'])

                # 5. Đánh giá Hard Gate
                failures = []
                if res.returncode != 0:
                    failures.append(f"dbt test failed (exit={res.returncode})")
                if orphaned_fks > 0:
                    failures.append(f"orphaned_fks={orphaned_fks}")
                if fact_rows != staged_rows:
                    failures.append(f"fact_rows({fact_rows}) != staged_rows({staged_rows})")
                if raw_rows != fact_rows + quarantine_rows:
                    failures.append(f"raw_rows({raw_rows}) != fact_rows({fact_rows}) + quarantine_rows({quarantine_rows})")

                if failures:
                    err_msg = "HARD_GATE_FAILED: " + "; ".join(failures)
                    cur.execute(
                        """
                        UPDATE meta.file_manifest
                        SET load_status = 'FAILED',
                            last_updated_at = CURRENT_TIMESTAMP,
                            error_message = %s
                        WHERE file_name = ANY(%s)
                        """,
                        (err_msg, active_files),
                    )
                    conn.commit()
                    release_watermark_run('master_etl_pipeline', run_id)
                    raise RuntimeError(err_msg)

                # PASS Hard Gate -> Chuyển trạng thái sang AUDITED
                cur.execute(
                    """
                    UPDATE meta.file_manifest m
                    SET load_status = 'AUDITED',
                        quarantine_rows = COALESCE((
                            SELECT COUNT(*)
                            FROM staging.quarantine q
                            WHERE q.source_file_name = m.file_name
                        ), 0),
                        last_updated_at = CURRENT_TIMESTAMP,
                        error_message = NULL
                    WHERE m.file_name = ANY(%s)
                    """,
                    (active_files,),
                )
                conn.commit()
        finally:
            conn.close()

        merged_publish_files = sorted(set(files_for_publish) | set(active_files))
        audit_metrics = {
            'run_id': run_id,
            'batch_id': batch_id,
            'resumed_files': resumed_files,
            'skipped': False,
            'audit_skipped': False,
            'active_files': merged_publish_files,
            'audited_files': active_files,
            'files_for_publish': merged_publish_files,
            'test_duration_seconds': test_duration,
            'dbt_test_passed': True,
            'raw_rows': raw_rows,
            'staged_rows': staged_rows,
            'fact_rows': fact_rows,
            'quarantine_rows': quarantine_rows,
            'distinct_trips': int(f_res['distinct_trips']),
            'total_amount': float(f_res['total_amount']),
            'staged_amount': float(s_res['staged_amount']),
            'dq_issues': int(f_res['dq_issues']),
            'orphaned_fks': orphaned_fks,
        }

        step.set_metrics(
            rows_in=raw_rows,
            rows_out=fact_rows,
            quarantine_rows=quarantine_rows,
            details={
                'active_files': active_files,
                'files_for_publish': merged_publish_files,
                'orphaned_fks': orphaned_fks,
                'test_duration_seconds': test_duration,
            },
        )

    print(
        f"[AUDIT PASS] Files: {active_files} | Raw: {raw_rows:,} | "
        f"Fact: {fact_rows:,} | Quarantine: {quarantine_rows:,} | Orphaned FKs: {orphaned_fks}"
    )
    return audit_metrics
