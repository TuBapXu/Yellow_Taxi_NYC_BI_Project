import time

from lab_project.data_loaders.scan_parquet_manifest import scan_and_register_manifest
from lab_project.utils.backfill_core import PIPELINE_NAME, plan_backfill_files
from lab_project.utils.step_tracker import get_pg_conn, resolve_run_id, track_step

if 'transformer' not in globals():
    from mage_ai.data_preparation.decorators import transformer
if 'test' not in globals():
    from mage_ai.data_preparation.decorators import test


@transformer
def backfill_scan_plan(prep_data, *args, **kwargs):
    """
    UP03 - Block 2: Quét danh mục Parquet theo tham số runtime, đăng ký meta.file_manifest
    và lập kế hoạch động (bỏ hard-code 36 file / 108M dòng).
    Runtime variables hỗ trợ:
      - data_dir     : thư mục chứa Parquet (mặc định '/home/src/external_data')
      - file_pattern : mẫu tên tệp (mặc định 'yellow_tripdata_*.parquet')
      - year         : tùy chọn lọc theo năm (vd: '2021')
      - max_files    : giới hạn số tệp xử lý trong phiên (vd: 1, 2 cho test)
      - force_reload : True để nạp lại kể cả tệp đã đủ dòng trong Fact
    """
    run_id = resolve_run_id(upstream_data=prep_data, kwargs=kwargs, prefix='backfill')
    data_dir = kwargs.get('data_dir', '/home/src/external_data')
    year = kwargs.get('year')
    default_pattern = f'yellow_tripdata_{year}-*.parquet' if year else 'yellow_tripdata_*.parquet'
    file_pattern = kwargs.get('file_pattern', default_pattern)
    max_files = kwargs.get('max_files')
    force_reload = bool(kwargs.get('force_reload', False))

    print(
        f"[BACKFILL 2/7: SCAN & PLAN] run_id={run_id} | dir={data_dir} | "
        f"pattern={file_pattern} | max_files={max_files} | force_reload={force_reload}",
        flush=True,
    )
    t0 = time.time()

    with track_step(
        PIPELINE_NAME,
        run_id,
        'backfill_scan_plan',
        details={
            'data_dir': str(data_dir),
            'file_pattern': file_pattern,
            'max_files': max_files,
            'force_reload': force_reload,
        },
    ) as step:
        df_manifest = scan_and_register_manifest(
            data_dir=data_dir,
            file_pattern=file_pattern,
            max_files=max_files,
            enable_master_recovery=False,
        )
        total_files = len(df_manifest)
        total_footer_rows = int(df_manifest['total_rows'].sum()) if total_files else 0

        conn = get_pg_conn()
        try:
            to_load, skipped = plan_backfill_files(conn, df_manifest, force_reload=force_reload)
        finally:
            conn.close()

        rows_to_load = sum(int(r['total_rows']) for r in to_load)
        all_file_names = [str(r['file_name']) for r in df_manifest.to_dict('records')]

        step.set_metrics(
            rows_in=total_footer_rows,
            rows_out=rows_to_load,
            details={
                'total_files': total_files,
                'to_load_count': len(to_load),
                'skipped_count': len(skipped),
                'to_load_files': [r['file_name'] for r in to_load],
                'skipped_files': [r['file_name'] for r in skipped],
            },
        )

    duration = round(time.time() - t0, 2)
    print(
        f"-> [PLAN OK] Tổng {total_files} file ({total_footer_rows:,} dòng) | "
        f"Cần nạp: {len(to_load)} ({rows_to_load:,} dòng) | Bỏ qua: {len(skipped)} ({duration}s).",
        flush=True,
    )
    return {
        'run_id': run_id,
        'data_dir': str(data_dir),
        'file_pattern': file_pattern,
        'force_reload': force_reload,
        'total_files': total_files,
        'total_footer_rows': total_footer_rows,
        'rows_to_load': rows_to_load,
        'all_file_names': all_file_names,
        'to_load': to_load,
        'skipped': skipped,
        'duration_seconds': duration,
    }


@test
def test_scan_plan_output(output, *args) -> None:
    assert output is not None and output.get('total_files', 0) > 0, 'Không tìm thấy tệp Parquet nào để lập kế hoạch'
