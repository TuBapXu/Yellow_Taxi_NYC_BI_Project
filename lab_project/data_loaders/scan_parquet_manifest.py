import os
import hashlib
from pathlib import Path
import pandas as pd
import pyarrow.parquet as pq
import psycopg2
from contextlib import nullcontext
from lab_project.utils.step_tracker import (
    open_watermark_run,
    release_watermark_run,
    resolve_run_id,
    track_step,
)
from lab_project.utils.master_recovery import recover_stale_master_batches

if 'data_loader' not in globals():
    from mage_ai.data_preparation.decorators import data_loader
if 'test' not in globals():
    from mage_ai.data_preparation.decorators import test

# 18 cột bắt buộc chung giữa 2 phiên bản (cột thứ 19 là airport_fee hoặc Airport_fee)
REQUIRED_COMMON_COLS = {
    'VendorID', 'tpep_pickup_datetime', 'tpep_dropoff_datetime',
    'passenger_count', 'trip_distance', 'RatecodeID',
    'store_and_fwd_flag', 'PULocationID', 'DOLocationID',
    'payment_type', 'fare_amount', 'extra', 'mta_tax',
    'tip_amount', 'tolls_amount', 'improvement_surcharge',
    'total_amount', 'congestion_surcharge'
}

RESUME_ACTION_MAP = {
    'STAGED': 'RESUME_STAGED',
    'FACT_LOADED': 'RESUME_FACT_LOADED',
    'AUDITED': 'RESUME_AUDITED',
}


def get_pg_conn():
    return psycopg2.connect(
        host=os.getenv('POSTGRES_HOST', 'postgres'),
        port=int(os.getenv('POSTGRES_PORT', 5432)),
        dbname=os.getenv('POSTGRES_DB', 'DW_DB'),
        user=os.getenv('POSTGRES_USER', 'postgres'),
        password=os.getenv('POSTGRES_PASSWORD', 'admin123')
    )


def compute_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with open(file_path, 'rb') as f:
        for chunk in iter(lambda: f.read(16 * 1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def detect_schema_version(pf: pq.ParquetFile) -> str:
    col_names = set(pf.schema_arrow.names)
    missing_common = REQUIRED_COMMON_COLS - col_names
    if missing_common:
        raise ValueError(f"MISSING_REQUIRED_COLUMNS: Thiếu các cột bắt buộc {missing_common}")

    has_lower = 'airport_fee' in col_names
    has_upper = 'Airport_fee' in col_names

    if has_lower and has_upper:
        raise ValueError("SCHEMA_ALIAS_CONFLICT: Tồn tại đồng thời 'airport_fee' và 'Airport_fee'")
    elif has_lower:
        return 'v1_2021_2022'
    elif has_upper:
        return 'v2_2023'
    else:
        raise ValueError("MISSING_AIRPORT_FEE: Không tìm thấy cột airport_fee / Airport_fee")


@data_loader
def scan_and_register_manifest(*args, **kwargs):
    """
    Task S01 + UP04/UP05+: Quét danh sách tệp Parquet, kiểm tra schema version,
    tính SHA-256, lấy tổng số dòng từ footer và đăng ký vào meta.file_manifest.
    Hỗ trợ Stage-Level Checkpoint Resume (STAGED / FACT_LOADED / AUDITED):
      - Nếu file khớp SHA-256 + total_rows và checkpoint đã được xác thực còn nguyên vẹn
        -> giữ nguyên mốc checkpoint và gắn action_status = RESUME_STAGED / RESUME_FACT_LOADED / RESUME_AUDITED.
      - Nếu file trên ổ đĩa bị thay đổi (khác SHA-256 hoặc số dòng) -> tự động hủy checkpoint cũ
        (dọn Staging/Quarantine/Fact của file đó) và đưa về PENDING để nạp mới.

    Runtime variables hỗ trợ:
    - data_dir: thư mục chứa file Parquet (mặc định: /home/src/external_data)
    - file_pattern: lọc tên file (mặc định: yellow_tripdata_*.parquet)
    - max_files: giới hạn số file nạp trong 1 lần chạy (mặc định: None -> tất cả)
    - force_reload: True để nạp lại toàn bộ từ đầu (mặc định: False)
    - recovery_mode: 'resume' (mặc định, chạy tiếp từ checkpoint) hoặc 'rollback'
    """
    enable_master_recovery = bool(kwargs.get('enable_master_recovery', True))
    force_reload = bool(kwargs.get('force_reload', False))
    recovery_mode = 'rollback' if force_reload else str(kwargs.get('recovery_mode', 'resume'))

    run_id = None
    if enable_master_recovery:
        run_id = resolve_run_id(kwargs=kwargs, prefix='master')
        open_watermark_run('master_etl_pipeline', run_id)
        try:
            recover_stale_master_batches(
                run_id,
                pipeline_name='master_etl_pipeline',
                recovery_mode=recovery_mode,
            )
        except Exception:
            release_watermark_run('master_etl_pipeline', run_id)
            raise

    data_dir = Path(kwargs.get('data_dir', '/home/src/external_data'))
    file_pattern = kwargs.get('file_pattern', 'yellow_tripdata_*.parquet')
    max_files = kwargs.get('max_files', None)

    step_cm = (
        track_step(
            'master_etl_pipeline',
            run_id,
            'scan_parquet_manifest',
            details={
                'data_dir': str(data_dir),
                'file_pattern': file_pattern,
                'max_files': max_files,
                'recovery_mode': recovery_mode,
                'force_reload': force_reload,
            },
        )
        if enable_master_recovery
        else nullcontext(None)
    )

    try:
        with step_cm as step:
            parquet_files = sorted(data_dir.glob(file_pattern))
            if not parquet_files:
                # Tìm đệ quy trong các thư mục con nếu đặt trong subfolder
                parquet_files = sorted(data_dir.rglob(file_pattern))

            if not parquet_files:
                raise FileNotFoundError(f"Không tìm thấy tệp Parquet nào khớp '{file_pattern}' tại {data_dir}")

            if max_files is not None:
                parquet_files = parquet_files[:int(max_files)]

            manifest_rows = []
            invalidated_checkpoints = []
            conn = get_pg_conn()
            try:
                with conn.cursor() as cur:
                    for p_file in parquet_files:
                        file_name = p_file.name
                        file_size = p_file.stat().st_size
                        file_sha256 = compute_sha256(p_file)

                        try:
                            pf = pq.ParquetFile(p_file)
                            total_rows = pf.metadata.num_rows
                            schema_ver = detect_schema_version(pf)
                            err_msg = None
                        except Exception as e:
                            total_rows = 0
                            schema_ver = 'INVALID_SCHEMA'
                            err_msg = str(e)

                        # Ưu tiên tra theo file_name trước, sau đó mới theo file_sha256
                        cur.execute(
                            """
                            SELECT file_id, file_sha256, total_rows, load_status, staged_rows, current_batch_id
                            FROM meta.file_manifest
                            WHERE file_name = %s
                            """,
                            (file_name,),
                        )
                        existing = cur.fetchone()
                        if existing is None:
                            cur.execute(
                                """
                                SELECT file_id, file_sha256, total_rows, load_status, staged_rows, current_batch_id
                                FROM meta.file_manifest
                                WHERE file_sha256 = %s
                                """,
                                (file_sha256,),
                            )
                            existing = cur.fetchone()

                        existing_sha = existing[1] if existing else None
                        existing_total = int(existing[2]) if existing and existing[2] is not None else None
                        existing_status = existing[3] if existing else None
                        existing_staged = int(existing[4]) if existing and existing[4] is not None else 0
                        existing_batch_id = existing[5] if existing else None

                        checkpoint_invalidated = False
                        if err_msg:
                            status = 'FAILED'
                            target_db_status = 'FAILED'
                        elif (
                            existing
                            and existing_sha == file_sha256
                            and existing_total == total_rows
                            and not force_reload
                            and existing_status in ('SUCCESS', 'PUBLISHED', 'COMPLETED_WITH_QUARANTINE')
                            and existing_staged == total_rows
                        ):
                            status = 'SKIP_ALREADY_LOADED'
                            target_db_status = existing_status
                        elif (
                            enable_master_recovery
                            and recovery_mode == 'resume'
                            and not force_reload
                            and existing
                            and existing_sha == file_sha256
                            and existing_total == total_rows
                            and existing_status in RESUME_ACTION_MAP
                            and (existing_status != 'STAGED' or existing_staged == total_rows)
                        ):
                            status = RESUME_ACTION_MAP[existing_status]
                            target_db_status = existing_status
                        else:
                            # Nếu trước đó tệp đang giữ checkpoint nhưng tệp nguồn trên đĩa đã thay đổi SHA/row -> hủy checkpoint cũ
                            if (
                                enable_master_recovery
                                and existing
                                and existing_status in RESUME_ACTION_MAP
                                and (existing_sha != file_sha256 or existing_total != total_rows or force_reload)
                            ):
                                cur.execute("DELETE FROM staging.raw_yellow_trips WHERE source_file_name = %s", (file_name,))
                                cur.execute("DELETE FROM staging.quarantine WHERE source_file_name = %s", (file_name,))
                                cur.execute('DELETE FROM dds."FactTaxiTrip" WHERE "SourceFileID" = %s', (existing[0],))
                                checkpoint_invalidated = True
                                invalidated_checkpoints.append({
                                    'file_name': file_name,
                                    'previous_status': existing_status,
                                    'reason': 'SOURCE_FILE_CHANGED_ON_DISK' if not force_reload else 'FORCE_RELOAD',
                                })
                                print(
                                    f"[CHECKPOINT INVALIDATED] {file_name}: tệp nguồn thay đổi SHA/số dòng "
                                    f"(từ mốc {existing_status}) -> đã dọn dữ liệu cũ và đưa về PENDING."
                                )
                            status = 'PENDING'
                            target_db_status = 'PENDING'

                        # Upsert vào bảng meta.file_manifest (bảo toàn load_status của tệp SKIP hoặc RESUME)
                        if checkpoint_invalidated:
                            cur.execute(
                                """
                                UPDATE meta.file_manifest
                                SET file_path = %s,
                                    file_sha256 = %s,
                                    file_size_bytes = %s,
                                    total_rows = %s,
                                    source_schema_version = %s,
                                    load_status = 'PENDING',
                                    current_batch_id = NULL,
                                    staged_rows = 0,
                                    fact_rows = 0,
                                    quarantine_rows = 0,
                                    last_updated_at = CURRENT_TIMESTAMP,
                                    error_message = 'Checkpoint invalidated: source file modified on disk'
                                WHERE file_name = %s
                                RETURNING file_id;
                                """,
                                (str(p_file), file_sha256, file_size, total_rows, schema_ver, file_name),
                            )
                            file_id = cur.fetchone()[0]
                        else:
                            cur.execute(
                                """
                                INSERT INTO meta.file_manifest (
                                    file_name, file_path, file_sha256, file_size_bytes,
                                    total_rows, source_schema_version, load_status,
                                    last_updated_at, error_message
                                )
                                VALUES (%s, %s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP, %s)
                                ON CONFLICT (file_name) DO UPDATE SET
                                    file_path = EXCLUDED.file_path,
                                    file_sha256 = EXCLUDED.file_sha256,
                                    file_size_bytes = EXCLUDED.file_size_bytes,
                                    total_rows = EXCLUDED.total_rows,
                                    source_schema_version = EXCLUDED.source_schema_version,
                                    load_status = EXCLUDED.load_status,
                                    last_updated_at = CURRENT_TIMESTAMP,
                                    error_message = EXCLUDED.error_message
                                RETURNING file_id;
                                """,
                                (
                                    file_name, str(p_file), file_sha256, file_size,
                                    total_rows, schema_ver, target_db_status, err_msg,
                                ),
                            )
                            file_id = cur.fetchone()[0]

                        row_dict = {
                            'file_id': int(file_id),
                            'file_name': file_name,
                            'file_path': str(p_file),
                            'file_sha256': file_sha256,
                            'file_size_mb': round(file_size / (1024 * 1024), 2),
                            'total_rows': total_rows,
                            'source_schema_version': schema_ver,
                            'action_status': status,
                            'current_batch_id': existing_batch_id if status.startswith('RESUME_') else None,
                            'error_message': err_msg,
                        }
                        if run_id is not None:
                            row_dict['run_id'] = run_id
                        manifest_rows.append(row_dict)
                conn.commit()
            finally:
                conn.close()

            if step is not None:
                pending_count = sum(1 for r in manifest_rows if r['action_status'] == 'PENDING')
                resumed_count = sum(1 for r in manifest_rows if r['action_status'].startswith('RESUME_'))
                skipped_count = sum(1 for r in manifest_rows if r['action_status'] == 'SKIP_ALREADY_LOADED')
                step.set_metrics(
                    rows_in=len(manifest_rows),
                    rows_out=pending_count + resumed_count,
                    details={
                        'total_files': len(manifest_rows),
                        'pending_files': pending_count,
                        'resumed_files': resumed_count,
                        'skipped_files': skipped_count,
                        'invalidated_checkpoints': invalidated_checkpoints,
                    },
                )
    except Exception:
        if enable_master_recovery and run_id:
            release_watermark_run('master_etl_pipeline', run_id)
        raise

    df_manifest = pd.DataFrame(manifest_rows)
    print(f"==> ĐÃ QUÉT {len(df_manifest)} FILE PARQUET VÀ CẬP NHẬT META.FILE_MANIFEST:")
    print(df_manifest[['file_name', 'total_rows', 'source_schema_version', 'action_status']].to_string(index=False))
    return df_manifest


@test
def test_manifest_not_empty(output, *args) -> None:
    assert output is not None and len(output) > 0, 'Danh sách manifest không được rỗng'
    failed_files = output[output['action_status'] == 'FAILED']
    assert len(failed_files) == 0, f"Có file lỗi schema: {failed_files[['file_name', 'error_message']].to_dict('records')}"
