import io
import os
import gc
import csv
import uuid
from contextlib import nullcontext
from datetime import datetime, timezone
import pandas as pd
import pyarrow.parquet as pq
import psycopg2

from lab_project.utils.step_tracker import resolve_run_id, track_step

if 'data_exporter' not in globals():
    from mage_ai.data_preparation.decorators import data_exporter

# Danh sách 24 cột mục tiêu của bảng staging.raw_yellow_trips
TARGET_STAGING_COLS = [
    'source_file_name', 'source_file_sha256', 'source_row_number',
    'load_batch_id', 'loaded_at_utc',
    'vendor_id', 'tpep_pickup_datetime', 'tpep_dropoff_datetime',
    'passenger_count', 'trip_distance', 'rate_code_id',
    'store_and_fwd_flag', 'pu_location_id', 'do_location_id',
    'payment_type', 'fare_amount', 'extra', 'mta_tax',
    'tip_amount', 'tolls_amount', 'improvement_surcharge',
    'total_amount', 'congestion_surcharge', 'airport_fee'
]

# Câu lệnh COPY chuẩn hỗ trợ schema.table cho copy_expert
COPY_SQL = f"""
    COPY staging.raw_yellow_trips ({', '.join(TARGET_STAGING_COLS)})
    FROM STDIN WITH (FORMAT TEXT, DELIMITER E'\\t', NULL '')
"""

# Thứ tự 18 cột đầu từ Parquet
PARQUET_SOURCE_ORDER = [
    'VendorID', 'tpep_pickup_datetime', 'tpep_dropoff_datetime',
    'passenger_count', 'trip_distance', 'RatecodeID',
    'store_and_fwd_flag', 'PULocationID', 'DOLocationID',
    'payment_type', 'fare_amount', 'extra', 'mta_tax',
    'tip_amount', 'tolls_amount', 'improvement_surcharge',
    'total_amount', 'congestion_surcharge'
]


def get_pg_conn():
    return psycopg2.connect(
        host=os.getenv('POSTGRES_HOST', 'postgres'),
        port=int(os.getenv('POSTGRES_PORT', 5432)),
        dbname=os.getenv('POSTGRES_DB', 'DW_DB'),
        user=os.getenv('POSTGRES_USER', 'postgres'),
        password=os.getenv('POSTGRES_PASSWORD', 'admin123')
    )


def format_series_for_staging(s: pd.Series, is_int_like: bool = False) -> pd.Series:
    """
    Chuyển Series từ PyArrow/Pandas sang chuỗi an toàn cho PostgreSQL COPY,
    giữ nguyên giá trị NULL (None) và cắt đuôi '.0' cho các cột mã nguyên bị lưu dạng float (vd: 1.0 -> '1'),
    nhưng giữ nguyên số lẻ như '1.5' để đẩy vào quarantine theo đúng Data Contract v1.2.
    """
    if pd.api.types.is_datetime64_any_dtype(s):
        return s.dt.strftime('%Y-%m-%d %H:%M:%S').where(s.notna(), None)

    res = s.astype(object).where(s.notna(), None)
    if is_int_like:
        res = res.map(
            lambda x: None if x is None else (
                str(int(x)) if isinstance(x, float) and x.is_integer() else str(x).removesuffix('.0')
            )
        )
    else:
        res = res.map(lambda x: None if x is None else str(x))
    return res


def _ensure_master_staging_logged(cur) -> bool:
    """Ensure staging.raw_yellow_trips is LOGGED for master_etl_pipeline so STAGED checkpoints survive power loss."""
    cur.execute("SELECT relpersistence FROM pg_class WHERE oid = 'staging.raw_yellow_trips'::regclass;")
    row = cur.fetchone()
    if row and row[0] != 'p':
        cur.execute("ALTER TABLE staging.raw_yellow_trips SET LOGGED;")
        return True
    return False


@data_exporter
def export_parquet_batches_to_staging(df_manifest: pd.DataFrame, *args, **kwargs):
    """
    UP04/UP05+ + Task S01: Đọc từng file Parquet theo chunk 100.000 dòng bằng PyArrow,
    hỗ trợ nạp nhiều file (>2 file/đợt) và Stage-Level Checkpoint Resume:
      - Giữ bảng staging.raw_yellow_trips ở chế độ LOGGED cho master_etl_pipeline.
      - Bỏ qua bước đọc/COPY cho các file đã đạt checkpoint RESUME_STAGED / RESUME_FACT_LOADED / RESUME_AUDITED.
      - Không bao giờ TRUNCATE xóa mất dữ liệu staging của các file đang giữ checkpoint STAGED/FACT_LOADED.
      - Chỉ chuyển trạng thái file vừa nạp sang 'STAGED' (không chốt sớm 'PUBLISHED').
    """
    batch_size = int(kwargs.get('batch_size', 100000))
    force_reload = bool(kwargs.get('force_reload', False))
    truncate_staging = bool(kwargs.get('truncate_staging', True))
    pipeline_name = str(kwargs.get('pipeline_name', 'master_etl_pipeline'))
    track_step_run = bool(kwargs.get('track_step_run', True))

    upstream_run_id = None
    if isinstance(df_manifest, pd.DataFrame) and 'run_id' in df_manifest.columns:
        non_null_ids = df_manifest['run_id'].dropna()
        if not non_null_ids.empty:
            upstream_run_id = str(non_null_ids.iloc[0])

    if kwargs.get('run_id'):
        run_id = str(kwargs['run_id'])
    elif upstream_run_id:
        run_id = upstream_run_id
    else:
        run_id = resolve_run_id(kwargs=kwargs, prefix='master')

    started_ts = datetime.now(timezone.utc)

    # Phân loại các tệp theo mốc checkpoint
    files_to_stage = []
    resumed_staged: list[str] = []
    resumed_fact_loaded: list[str] = []
    resumed_audited: list[str] = []
    skipped_already_loaded: list[str] = []
    preserved_batch_id: str | None = None

    for _, row in df_manifest.iterrows():
        action = str(row['action_status'])
        fname = str(row['file_name'])
        row_batch_id = row['current_batch_id'] if 'current_batch_id' in row and pd.notna(row['current_batch_id']) else None

        if not force_reload and action == 'SKIP_ALREADY_LOADED':
            skipped_already_loaded.append(fname)
        elif not force_reload and pipeline_name == 'master_etl_pipeline' and action == 'RESUME_STAGED':
            resumed_staged.append(fname)
            if preserved_batch_id is None and row_batch_id:
                preserved_batch_id = str(row_batch_id)
        elif not force_reload and pipeline_name == 'master_etl_pipeline' and action == 'RESUME_FACT_LOADED':
            resumed_fact_loaded.append(fname)
            if preserved_batch_id is None and row_batch_id:
                preserved_batch_id = str(row_batch_id)
        elif not force_reload and pipeline_name == 'master_etl_pipeline' and action == 'RESUME_AUDITED':
            resumed_audited.append(fname)
            if preserved_batch_id is None and row_batch_id:
                preserved_batch_id = str(row_batch_id)
        else:
            files_to_stage.append(row)

    staged_target_names = [str(r['file_name']) for r in files_to_stage]
    files_for_transform = sorted(set(staged_target_names) | set(resumed_staged))
    files_for_audit = sorted(set(files_for_transform) | set(resumed_fact_loaded))
    files_for_publish = sorted(set(files_for_audit) | set(resumed_audited))
    resumed_files_map = {
        'STAGED': sorted(resumed_staged),
        'FACT_LOADED': sorted(resumed_fact_loaded),
        'AUDITED': sorted(resumed_audited),
    }

    conn = get_pg_conn()
    total_processed_all_files = 0
    staged_files = []
    pipeline_batch_id = str(uuid.uuid4()) if files_to_stage or not files_for_publish else preserved_batch_id

    step_cm = (
        track_step(
            pipeline_name,
            run_id,
            'export_parquet_chunks',
            batch_id=None,
            details={
                'candidate_files': len(df_manifest),
                'files_to_stage': len(files_to_stage),
                'resumed_files': resumed_files_map,
            },
        )
        if track_step_run
        else nullcontext(None)
    )

    with step_cm as step:
        try:
            # Trường hợp 1: Mọi file đều đã PUBLISHED (Idempotent no-op, Delta = 0)
            if not files_to_stage and not files_for_publish:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO meta.batch_log (batch_id, pipeline_name, batch_status, quality_rule_version, started_at)
                        VALUES (
                            %s, %s, 'STARTED',
                            COALESCE((SELECT rule_version FROM meta.dq_rule_config WHERE is_active ORDER BY effective_from DESC LIMIT 1), 'v1.2'),
                            %s
                        )
                        """,
                        (pipeline_batch_id, pipeline_name, started_ts),
                    )
                conn.commit()
                if step is not None:
                    step.set_metrics(batch_id=pipeline_batch_id)

                for _, row in df_manifest.iterrows():
                    print(
                        f"[SKIP] {row['file_name']} (SHA256: {str(row['file_sha256'])[:10]}...) "
                        f"đã nạp đủ {int(row['total_rows']):,} dòng trước đó."
                    )
                finished_ts = datetime.now(timezone.utc)
                duration_sec = round((finished_ts - started_ts).total_seconds(), 2)
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE meta.batch_log
                        SET batch_status = 'COMPLETED',
                            finished_at = %s,
                            duration_seconds = %s,
                            processed_records = 0
                        WHERE batch_id = %s
                        """,
                        (finished_ts, duration_sec, pipeline_batch_id),
                    )
                conn.commit()
                if step is not None:
                    step.mark_skipped(
                        'ALL_FILES_ALREADY_LOADED',
                        details={'candidate_files': len(df_manifest), 'duration_seconds': duration_sec},
                    )
                print(f"==> [SKIP] Tất cả {len(df_manifest)} file đã nạp trước đó (Idempotent, Delta = 0).")
                return {
                    'run_id': run_id,
                    'batch_id': pipeline_batch_id,
                    'staged_files': [],
                    'resumed_files': resumed_files_map,
                    'files_for_transform': [],
                    'files_for_audit': [],
                    'files_for_publish': [],
                    'total_rows': 0,
                    'duration_seconds': duration_sec,
                    'skipped': True,
                    'export_skipped': True,
                }

            # Trường hợp 2: Không có file PENDING mới cần COPY, nhưng có file chạy tiếp từ STAGED / FACT_LOADED / AUDITED
            if not files_to_stage and files_for_publish:
                with conn.cursor() as cur:
                    if preserved_batch_id is None:
                        cur.execute(
                            """
                            SELECT current_batch_id
                            FROM meta.file_manifest
                            WHERE file_name = ANY(%s) AND current_batch_id IS NOT NULL
                            ORDER BY file_id LIMIT 1
                            """,
                            (files_for_publish,),
                        )
                        r_bid = cur.fetchone()
                        if r_bid and r_bid[0]:
                            preserved_batch_id = str(r_bid[0])
                            pipeline_batch_id = preserved_batch_id

                    if resumed_staged or resumed_fact_loaded:
                        # Bảo vệ toàn bộ các file đang có checkpoint STAGED / FACT_LOADED trong staging
                        cur.execute(
                            """
                            SELECT file_name FROM meta.file_manifest
                            WHERE load_status IN ('STAGED', 'FACT_LOADED')
                            """
                        )
                        protected = [r[0] for r in cur.fetchall()]
                        if protected:
                            cur.execute(
                                "DELETE FROM staging.raw_yellow_trips WHERE source_file_name <> ALL(%s);",
                                (protected,),
                            )
                        cur.execute("ANALYZE staging.raw_yellow_trips;")
                conn.commit()

                if resumed_staged:
                    skip_reason = 'RESUMED_FROM_STAGED'
                elif resumed_fact_loaded:
                    skip_reason = 'RESUMED_FROM_FACT_LOADED'
                else:
                    skip_reason = 'RESUMED_FROM_AUDITED'

                duration_sec = round((datetime.now(timezone.utc) - started_ts).total_seconds(), 2)
                if step is not None:
                    if pipeline_batch_id:
                        step.set_metrics(batch_id=pipeline_batch_id)
                    step.mark_skipped(
                        skip_reason,
                        details={
                            'resumed_files': resumed_files_map,
                            'files_for_transform': files_for_transform,
                            'files_for_audit': files_for_audit,
                            'files_for_publish': files_for_publish,
                            'duration_seconds': duration_sec,
                        },
                    )
                print(
                    f"==> [RESUME SKIP] Bỏ qua đọc Parquet & nạp Staging ({skip_reason}) cho "
                    f"{len(files_for_publish)} tệp: {resumed_files_map}."
                )
                return {
                    'run_id': run_id,
                    'batch_id': pipeline_batch_id,
                    'staged_files': [],
                    'resumed_files': resumed_files_map,
                    'files_for_transform': files_for_transform,
                    'files_for_audit': files_for_audit,
                    'files_for_publish': files_for_publish,
                    'total_rows': 0,
                    'duration_seconds': duration_sec,
                    'skipped': False,
                    'export_skipped': True,
                }

            # Trường hợp 3: Có file cần nạp vào Staging (có thể kèm theo các file đang resume)
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO meta.batch_log (batch_id, pipeline_name, batch_status, quality_rule_version, started_at)
                    VALUES (
                        %s, %s, 'STARTED',
                        COALESCE((SELECT rule_version FROM meta.dq_rule_config WHERE is_active ORDER BY effective_from DESC LIMIT 1), 'v1.2'),
                        %s
                    )
                    """,
                    (pipeline_batch_id, pipeline_name, started_ts),
                )

                # Đảm bảo staging.raw_yellow_trips ở chế độ LOGGED cho master_etl_pipeline
                if pipeline_name == 'master_etl_pipeline':
                    switched = _ensure_master_staging_logged(cur)
                    if switched:
                        print("[SAFE-STAGING] Đã chuyển staging.raw_yellow_trips sang LOGGED để bảo toàn checkpoint khi mất điện.")

                # Chỉ TRUNCATE khi không có tệp nào khác đang giữ checkpoint STAGED/FACT_LOADED cần bảo toàn
                if truncate_staging:
                    protected_staging_files = []
                    if pipeline_name == 'master_etl_pipeline' and not force_reload:
                        cur.execute(
                            """
                            SELECT file_name
                            FROM meta.file_manifest
                            WHERE load_status IN ('STAGED', 'FACT_LOADED')
                              AND NOT (file_name = ANY(%s))
                            """,
                            (staged_target_names,),
                        )
                        protected_staging_files = [r[0] for r in cur.fetchall()]

                    if protected_staging_files:
                        cur.execute(
                            "DELETE FROM staging.raw_yellow_trips WHERE source_file_name <> ALL(%s);",
                            (protected_staging_files,),
                        )
                        print(
                            f"[RESUME PROTECT] Giữ nguyên dữ liệu staging của {len(protected_staging_files)} "
                            f"tệp đang có checkpoint: {protected_staging_files}"
                        )
                    else:
                        cur.execute("TRUNCATE TABLE staging.raw_yellow_trips;")
            conn.commit()
            if step is not None:
                step.set_metrics(batch_id=pipeline_batch_id)

            for fname in skipped_already_loaded:
                print(f"[SKIP] {fname} đã nạp đủ trước đó.")
            for stg_stage, fnames in resumed_files_map.items():
                for fname in fnames:
                    print(f"[RESUME] {fname}: giữ nguyên checkpoint {stg_stage} -> bỏ qua bước nạp Staging.")

            for row in files_to_stage:
                file_name = str(row['file_name'])
                file_path = str(row['file_path'])
                file_sha256 = str(row['file_sha256'])
                expected_rows = int(row['total_rows'])
                schema_ver = str(row['source_schema_version'])
                action_status = str(row['action_status'])

                if action_status == 'FAILED':
                    raise RuntimeError(f"Dừng nạp do file {file_name} vi phạm schema: {row['error_message']}")

                airport_col = 'airport_fee' if schema_ver == 'v1_2021_2022' else 'Airport_fee'
                read_cols = PARQUET_SOURCE_ORDER + [airport_col]

                print(f"[START] Đang nạp {file_name} ({expected_rows:,} dòng, schema={schema_ver}, chunk={batch_size:,})...")
                loaded_at_str = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')

                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE meta.file_manifest
                        SET load_status = 'PROCESSING',
                            current_batch_id = %s,
                            last_updated_at = CURRENT_TIMESTAMP,
                            error_message = NULL
                        WHERE file_name = %s
                        """,
                        (pipeline_batch_id, file_name),
                    )

                    # Xóa riêng dữ liệu cũ của file hiện tại (an toàn cho cả chế độ đa file & resume)
                    cur.execute(
                        """
                        DELETE FROM staging.raw_yellow_trips
                        WHERE source_file_name = %s OR source_file_sha256 = %s
                        """,
                        (file_name, file_sha256),
                    )
                conn.commit()

                pf = pq.ParquetFile(file_path)
                current_row_num = 0

                try:
                    with conn.cursor() as cur:
                        for record_batch in pf.iter_batches(batch_size=batch_size, columns=read_cols):
                            chunk_len = record_batch.num_rows
                            df_chunk = record_batch.to_pandas()

                            out_df = pd.DataFrame({
                                'source_file_name': file_name,
                                'source_file_sha256': file_sha256,
                                'source_row_number': range(current_row_num + 1, current_row_num + chunk_len + 1),
                                'load_batch_id': pipeline_batch_id,
                                'loaded_at_utc': loaded_at_str,
                                'vendor_id': format_series_for_staging(df_chunk['VendorID'], is_int_like=True),
                                'tpep_pickup_datetime': format_series_for_staging(df_chunk['tpep_pickup_datetime']),
                                'tpep_dropoff_datetime': format_series_for_staging(df_chunk['tpep_dropoff_datetime']),
                                'passenger_count': format_series_for_staging(df_chunk['passenger_count'], is_int_like=True),
                                'trip_distance': format_series_for_staging(df_chunk['trip_distance']),
                                'rate_code_id': format_series_for_staging(df_chunk['RatecodeID'], is_int_like=True),
                                'store_and_fwd_flag': format_series_for_staging(df_chunk['store_and_fwd_flag']),
                                'pu_location_id': format_series_for_staging(df_chunk['PULocationID'], is_int_like=True),
                                'do_location_id': format_series_for_staging(df_chunk['DOLocationID'], is_int_like=True),
                                'payment_type': format_series_for_staging(df_chunk['payment_type'], is_int_like=True),
                                'fare_amount': format_series_for_staging(df_chunk['fare_amount']),
                                'extra': format_series_for_staging(df_chunk['extra']),
                                'mta_tax': format_series_for_staging(df_chunk['mta_tax']),
                                'tip_amount': format_series_for_staging(df_chunk['tip_amount']),
                                'tolls_amount': format_series_for_staging(df_chunk['tolls_amount']),
                                'improvement_surcharge': format_series_for_staging(df_chunk['improvement_surcharge']),
                                'total_amount': format_series_for_staging(df_chunk['total_amount']),
                                'congestion_surcharge': format_series_for_staging(df_chunk['congestion_surcharge']),
                                'airport_fee': format_series_for_staging(df_chunk[airport_col])
                            })

                            buf = io.StringIO()
                            out_df.to_csv(
                                buf,
                                sep='\t',
                                header=False,
                                index=False,
                                na_rep='',
                                quoting=csv.QUOTE_NONE,
                            )
                            buf.seek(0)

                            cur.copy_expert(COPY_SQL, buf)

                            current_row_num += chunk_len
                            print(f"  -> Đã nạp chunk: {current_row_num:,} / {expected_rows:,} dòng...")
                            del df_chunk, out_df, buf
                            gc.collect()

                        if current_row_num != expected_rows:
                            raise RuntimeError(
                                f"ROW_COUNT_MISMATCH trên {file_name}: Đã nạp {current_row_num} != Footer {expected_rows}"
                            )

                        # UP04: Chỉ đặt 'STAGED' ở đây; chỉ chốt 'PUBLISHED' sau khi Hard Gate PASS
                        cur.execute(
                            """
                            UPDATE meta.file_manifest
                            SET load_status = 'STAGED',
                                staged_rows = %s,
                                first_loaded_at = COALESCE(first_loaded_at, CURRENT_TIMESTAMP),
                                last_updated_at = CURRENT_TIMESTAMP,
                                error_message = NULL
                            WHERE file_name = %s
                            """,
                            (current_row_num, file_name),
                        )

                    conn.commit()
                    total_processed_all_files += current_row_num
                    staged_files.append(file_name)
                    print(f"[STAGED] Hoàn tất nạp staging {file_name}: khớp 100% ({current_row_num:,} / {expected_rows:,} dòng).")

                except Exception as file_err:
                    conn.rollback()
                    with conn.cursor() as cur:
                        cur.execute(
                            """
                            UPDATE meta.file_manifest
                            SET load_status = 'FAILED',
                                last_updated_at = CURRENT_TIMESTAMP,
                                error_message = %s
                            WHERE file_name = %s
                            """,
                            (str(file_err), file_name),
                        )
                    conn.commit()
                    raise file_err

            finished_ts = datetime.now(timezone.utc)
            duration_sec = round((finished_ts - started_ts).total_seconds(), 2)
            with conn.cursor() as cur:
                # Cap nhat thong ke planner ngay sau COPY de tranh Nested Loop 11-Dim trong FactTaxiTrip
                cur.execute("ANALYZE staging.raw_yellow_trips;")
                cur.execute(
                    """
                    UPDATE meta.batch_log
                    SET batch_status = 'COMPLETED',
                        finished_at = %s,
                        duration_seconds = %s,
                        processed_records = %s
                    WHERE batch_id = %s
                    """,
                    (finished_ts, duration_sec, total_processed_all_files, pipeline_batch_id),
                )
            conn.commit()

            if step is not None:
                step.set_metrics(
                    rows_in=total_processed_all_files,
                    rows_out=total_processed_all_files,
                    details={
                        'staged_files': staged_files,
                        'resumed_files': resumed_files_map,
                        'files_for_transform': files_for_transform,
                        'files_for_audit': files_for_audit,
                        'files_for_publish': files_for_publish,
                        'duration_seconds': duration_sec,
                    },
                )
            print(f"==> HOÀN TẤT STAGING BATCH {pipeline_batch_id}: {len(staged_files)} file mới, {total_processed_all_files:,} dòng trong {duration_sec}s.")
            return {
                'run_id': run_id,
                'batch_id': pipeline_batch_id,
                'staged_files': staged_files,
                'resumed_files': resumed_files_map,
                'files_for_transform': files_for_transform,
                'files_for_audit': files_for_audit,
                'files_for_publish': files_for_publish,
                'total_rows': total_processed_all_files,
                'duration_seconds': duration_sec,
                'skipped': False,
                'export_skipped': False,
            }

        except Exception as e:
            conn.rollback()
            if pipeline_batch_id and files_to_stage:
                finished_ts = datetime.now(timezone.utc)
                duration_sec = round((finished_ts - started_ts).total_seconds(), 2)
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE meta.batch_log
                        SET batch_status = 'FAILED',
                            finished_at = %s,
                            duration_seconds = %s,
                            processed_records = %s,
                            error_message = %s
                        WHERE batch_id = %s
                        """,
                        (finished_ts, duration_sec, total_processed_all_files, str(e), pipeline_batch_id),
                    )
                conn.commit()
            raise e
        finally:
            conn.close()
