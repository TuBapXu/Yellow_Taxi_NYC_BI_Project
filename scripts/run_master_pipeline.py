#!/usr/bin/env python3
"""
UP04/UP05+ + TASK T03 - MASTER ETL PIPELINE RUNNER (RESILIENT CHECKPOINT-RESUME & MULTI-FILE)
Hỗ trợ:
  1. Stage-Level Checkpoint Resume (mặc định --recovery-mode resume):
     - Kiểm chứng toàn vẹn checkpoint STAGED / FACT_LOADED / AUDITED trước khi chạy tiếp từ chặng dừng.
     - Tự động rollback PROCESSING (nạp dở Staging) hoặc fallback về mốc an toàn nếu dữ liệu checkpoint hỏng.
     - Hỗ trợ --recovery-mode rollback nếu muốn buộc xóa & chạy lại từ đầu.
  2. Chạy trọn chu trình từng tệp (hỗ trợ > 2 tệp mới trong cùng 1 đợt chạy).
  3. Hard Gate dừng đỏ thật khi dbt test hoặc đối soát lệch.
  4. Chỉ chốt PUBLISHED và cập nhật LSET ở block cuối cùng cho từng tệp đã PASS.

Cách chạy:
  - 1 tệp cụ thể:       python scripts/run_master_pipeline.py yellow_tripdata_2022-10.parquet
  - Nhiều tệp cụ thể:   python scripts/run_master_pipeline.py yellow_tripdata_2022-10.parquet yellow_tripdata_2022-11.parquet
  - Tất cả tệp PENDING: python scripts/run_master_pipeline.py --all-pending
  - Giới hạn số tệp:    python scripts/run_master_pipeline.py --all-pending --max-files 3
  - Buộc rollback:      python scripts/run_master_pipeline.py --all-pending --recovery-mode rollback
"""
import argparse
import os
import sys
import time
from pathlib import Path

# Thêm đường dẫn project vào sys.path
root_dir = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root_dir))

from lab_project.utils.step_tracker import (
    get_pg_conn,
    open_watermark_run,
    release_watermark_run,
    resolve_run_id,
)
from lab_project.data_loaders.check_or_ingest_zones import check_or_ingest_zones
from lab_project.data_loaders.scan_parquet_manifest import scan_and_register_manifest
from lab_project.data_exporters.export_parquet_chunks import export_parquet_batches_to_staging
from lab_project.transformers.dbt_staging_and_dims import dbt_staging_and_dims as run_dbt_staging_and_dims
from lab_project.transformers.load_quarantine import load_quarantine as run_load_quarantine
from lab_project.transformers.dbt_fact_incremental import dbt_fact_incremental as run_dbt_fact_incremental
from lab_project.transformers.quality_audit_and_tests import quality_audit_and_tests as run_dbt_test_and_audit
from lab_project.transformers.dbt_build_bi_marts import dbt_build_bi_marts as run_dbt_build_bi_marts
from lab_project.data_exporters.record_benchmark_metrics import record_benchmark_metrics


def _cleanup_mock_rows():
    try:
        conn = get_pg_conn()
        with conn.cursor() as cur:
            cur.execute(
                """
                DELETE FROM dds."FactTaxiTrip"
                WHERE "SourceFileID" IN (
                    SELECT file_id FROM meta.file_manifest WHERE file_name LIKE 'mock%'
                )
                """
            )
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[WARN] Không thể kiểm tra dữ liệu mock cũ: {e}")


def run_pipeline(
    target_files: list[str] | None = None,
    *,
    all_pending: bool = False,
    data_dir: str = '/home/src/external_data',
    max_files: int | None = None,
    force_reload: bool = False,
    recovery_mode: str = 'resume',
    batch_size: int = 100000,
    write_benchmark: bool | None = None,
):
    print("=" * 80)
    print(f"🚀 [UP04/UP05+] BẮT ĐẦU MASTER ETL PIPELINE (mode={recovery_mode}, force_reload={force_reload})")
    print("=" * 80)

    start_all = time.time()
    _cleanup_mock_rows()

    # --------------------------------------------------------------------------
    # CHẶNG 0: KIỂM TRA & NẠP DIMZONE / SHAPEFILE (CHẠY 1 LẦN)
    # --------------------------------------------------------------------------
    print("\n--- [CHẶNG 0] KIỂM TRA & NẠP DIMZONE & SHAPEFILE ---")
    t0 = time.time()
    zones_res = check_or_ingest_zones()
    print(f"-> Hoàn tất chặng 0 trong {round(time.time() - t0, 2)}s (Trạng thái: {zones_res.get('status')})")

    # --------------------------------------------------------------------------
    # CHẶNG 1: QUÉT MANIFEST + XÁC THỰC / PHỤC HỒI CHECKPOINT (RECOVERY)
    # --------------------------------------------------------------------------
    scan_run_id = resolve_run_id(prefix='master_scan')
    file_pattern = (
        'yellow_tripdata_*.parquet'
        if (all_pending or not target_files or len(target_files) > 1)
        else target_files[0]
    )
    print(f"\n--- [CHẶNG 1] QUÉT MANIFEST & CHECKPOINT RECOVERY (pattern={file_pattern}, mode={recovery_mode}) ---")
    df_manifest = scan_and_register_manifest(
        data_dir=data_dir,
        file_pattern=file_pattern,
        force_reload=force_reload,
        recovery_mode=recovery_mode,
        run_id=scan_run_id,
    )

    # Lọc đúng các tệp cần chạy (bao gồm PENDING và RESUME_STAGED / RESUME_FACT_LOADED / RESUME_AUDITED)
    if target_files and not all_pending:
        df_work = df_manifest[df_manifest['file_name'].isin(target_files)].copy()
    else:
        df_work = df_manifest.copy()

    if not force_reload:
        df_work = df_work[df_work['action_status'] != 'SKIP_ALREADY_LOADED'].copy()

    if max_files is not None:
        df_work = df_work.head(int(max_files)).copy()

    if df_work.empty:
        release_watermark_run('master_etl_pipeline', scan_run_id)
        print("\n[INFO] Không có tệp PENDING / RESUME nào cần xử lý. Kết thúc an toàn.")
        return []

    print(
        f"\n==> Sẽ xử lý {len(df_work)} tệp: "
        f"{[(r['file_name'], r['action_status']) for _, r in df_work.iterrows()]}"
    )

    # --------------------------------------------------------------------------
    # VÒNG LẶP TRỌN CHU TRÌNH (HOẶC CHẠY TIẾP TỪ CHECKPOINT) CHO TỪNG TỆP
    # --------------------------------------------------------------------------
    results = []
    for idx, (_, row) in enumerate(df_work.iterrows(), start=1):
        fname = row['file_name']
        action_st = row['action_status']
        file_run_id = resolve_run_id(prefix=f"master_{idx}")
        single_df = df_work[df_work['file_name'] == fname].copy()

        print("\n" + "-" * 80)
        print(f"▶ [{idx}/{len(df_work)}] BẮT ĐẦU CHU TRÌNH TỆP: {fname} (action={action_st}, run_id={file_run_id})")
        print("-" * 80)

        t_file = time.time()
        open_watermark_run('master_etl_pipeline', file_run_id)

        try:
            # Chặng 2: PyArrow Ingestion -> Staging (bỏ qua nếu RESUME_STAGED / RESUME_FACT_LOADED / RESUME_AUDITED)
            export_res = export_parquet_batches_to_staging(
                single_df,
                batch_size=batch_size,
                force_reload=force_reload,
                truncate_staging=True,
                run_id=file_run_id,
            )

            # Chặng 3: dbt Staging Views & 8 Dimensions (bỏ qua nếu RESUME_FACT_LOADED / RESUME_AUDITED)
            stg_res = run_dbt_staging_and_dims(export_res, run_id=file_run_id)

            # Chặng 3B: Quarantine lỗi ép kiểu (bỏ qua nếu RESUME_FACT_LOADED / RESUME_AUDITED)
            quar_res = run_load_quarantine(stg_res, run_id=file_run_id)

            # Chặng 4: dbt Fact Incremental (bỏ qua nếu RESUME_FACT_LOADED / RESUME_AUDITED)
            fact_res = run_dbt_fact_incremental(quar_res, target_file=fname, run_id=file_run_id)

            # Chặng 5: Hard Gate (chạy thật từ FACT_LOADED; bỏ qua chỉ khi RESUME_AUDITED)
            audit_res = run_dbt_test_and_audit(fact_res, target_file=fname, run_id=file_run_id)

            # Chặng 5B: Cập nhật & đối soát tầng BI Pre-Aggregation Mart (schema mart)
            mart_res = run_dbt_build_bi_marts(audit_res, run_id=file_run_id)

            # Chặng 6: Chốt PUBLISHED + nâng LSET + xuất benchmark
            bm_kwargs = {'file_pattern': fname, 'run_id': file_run_id}
            if write_benchmark is not None:
                bm_kwargs['write_benchmark'] = write_benchmark
            pub_res = record_benchmark_metrics(mart_res, **bm_kwargs)

            elapsed = round(time.time() - t_file, 2)
            print(f"✅ [{idx}/{len(df_work)}] HOÀN TẤT {fname} -> {pub_res.get('status_by_file', {}).get(fname, 'PUBLISHED')} trong {elapsed}s.")
            results.append(pub_res)

        except Exception as exc:
            release_watermark_run('master_etl_pipeline', file_run_id)
            print(f"❌ [{idx}/{len(df_work)}] DỪNG TẠI TỆP {fname}: {exc}")
            raise

    total_sec = round(time.time() - start_all, 2)
    print("\n" + "=" * 80)
    print(f"🎉 [HOÀN TẤT] Đã chốt PUBLISHED {len(results)}/{len(df_work)} tệp trong {total_sec}s.")
    print("=" * 80)
    return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='UP04/UP05+ Resilient Checkpoint-Resume Master ETL Runner')
    parser.add_argument('files', nargs='*', help='Danh sách tên tệp Parquet cần nạp')
    parser.add_argument('--all-pending', action='store_true', help='Nạp toàn bộ các tệp PENDING / RESUME')
    parser.add_argument('--data-dir', default='/home/src/external_data', help='Thư mục chứa tệp Parquet')
    parser.add_argument('--max-files', type=int, default=None, help='Giới hạn số tệp nạp trong đợt')
    parser.add_argument('--batch-size', type=int, default=100000, help='Số dòng mỗi chunk PyArrow')
    parser.add_argument('-f', '--force-reload', action='store_true', help='Nạp lại từ đầu kể cả tệp đã PUBLISHED/checkpoint')
    parser.add_argument(
        '--recovery-mode',
        choices=['resume', 'rollback'],
        default='resume',
        help='Chế độ phục hồi sau sự cố: resume (chạy tiếp từ checkpoint, mặc định) hoặc rollback (xóa chạy lại)',
    )
    parser.add_argument('--no-benchmark', action='store_true', help='Không ghi đè benchmark_1m.csv')
    args = parser.parse_args()

    target_list = args.files if args.files else (None if args.all_pending else ['yellow_tripdata_2021-01.parquet'])
    run_pipeline(
        target_files=target_list,
        all_pending=args.all_pending,
        data_dir=args.data_dir,
        max_files=args.max_files,
        force_reload=args.force_reload,
        recovery_mode=args.recovery_mode,
        batch_size=args.batch_size,
        write_benchmark=False if args.no_benchmark else None,
    )
