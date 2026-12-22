import time

from lab_project.data_loaders.check_or_ingest_zones import check_or_ingest_zones
from lab_project.utils.backfill_core import PIPELINE_NAME, run_dbt_cmd
from lab_project.utils.step_tracker import (
    get_pg_conn,
    open_watermark_run,
    resolve_run_id,
    track_step,
)

if 'data_loader' not in globals():
    from mage_ai.data_preparation.decorators import data_loader
if 'test' not in globals():
    from mage_ai.data_preparation.decorators import test


DIM_MIN_ROWS = {
    'DimDate': 3654,
    'DimTime': 1441,
    'DimZone': 266,
    'DimVendor': 3,
    'DimPaymentType': 7,
    'DimRateCode': 7,
    'DimPassengerGroup': 4,
    'DimDistanceBand': 6,
}


def _check_dims_and_meta(conn) -> tuple[dict, int, bool]:
    dim_counts = {}
    with conn.cursor() as cur:
        for dim in DIM_MIN_ROWS:
            cur.execute(f'SELECT COUNT(*) FROM dds."{dim}";')
            dim_counts[dim] = int(cur.fetchone()[0])

        cur.execute(
            """
            SELECT COUNT(DISTINCT rule_code)
            FROM meta.dq_rule_config
            WHERE is_active;
            """
        )
        dq_active_rules = int(cur.fetchone()[0])

        cur.execute(
            """
            SELECT COUNT(*) FROM information_schema.tables
            WHERE table_schema = 'staging'
              AND table_name IN ('seed_vendor_mapping', 'seed_rate_code_mapping');
            """
        )
        seeds_ready = int(cur.fetchone()[0]) == 2
    conn.commit()
    dims_ready = seeds_ready and all(dim_counts[d] >= min_n for d, min_n in DIM_MIN_ROWS.items())
    return dim_counts, dq_active_rules, dims_ready


@data_loader
def backfill_prepare(*args, **kwargs):
    """
    UP03 - Block 1: Chuẩn bị hạ tầng kho dữ liệu DW_DB trước khi Backfill.
    - Mở phiên chạy run_id & ghi watermark (cet / active_run_id) vào meta.etl_watermark
    - Kiểm tra meta.dq_rule_config (UP01), PostGIS & Zones (nạp nếu thiếu)
    - Tự động dựng seeds + staging + 8 Dims khi DB mới (hoặc rebuild_dims=True);
      nếu 8 Dims đã sẵn sàng, chỉ làm mới view staging để tránh re-validate 11 FKs trên bảng Fact lớn.
    - Ghi vết trạng thái vào meta.pipeline_step_run.
    """
    run_id = resolve_run_id(kwargs=kwargs, prefix='backfill')
    rebuild_dims = bool(kwargs.get('rebuild_dims', False))
    skip_dims = bool(kwargs.get('skip_dims', False))

    print(f"[BACKFILL 1/8: PREPARE] run_id={run_id} | Kiểm tra hạ tầng kho dữ liệu...", flush=True)
    t0 = time.time()

    watermark = open_watermark_run(PIPELINE_NAME, run_id)

    with track_step(
        PIPELINE_NAME,
        run_id,
        'backfill_prepare',
        details={'rebuild_dims': rebuild_dims, 'skip_dims': skip_dims},
    ) as step:
        zones_res = check_or_ingest_zones()

        conn = get_pg_conn()
        try:
            dim_counts, dq_active_rules, dims_ready = _check_dims_and_meta(conn)
        finally:
            conn.close()

        if dq_active_rules < 26:
            raise RuntimeError(
                f"meta.dq_rule_config chưa đủ 26 rule đang bật (hiện có {dq_active_rules}). "
                "Cần chạy postgres/init/02_metadata_upgrade.sql trước."
            )

        rebuilt_dims = False
        if not skip_dims:
            if rebuild_dims or not dims_ready:
                print("-> Dựng lại seeds, staging views và 8 bảng chiều...", flush=True)
                run_dbt_cmd(['dbt', 'seed', '--full-refresh', '--profiles-dir', '.'], desc='dbt seed')
                run_dbt_cmd(
                    ['dbt', 'run', '--select', 'staging', 'marts.dims', '--threads', '1', '--profiles-dir', '.'],
                    desc='dbt staging & 8 dims',
                )
                rebuilt_dims = True
            else:
                print("-> 8 bảng chiều đã sẵn sàng; chỉ làm mới view tầng staging...", flush=True)
                run_dbt_cmd(
                    ['dbt', 'run', '--select', 'staging', '--threads', '1', '--profiles-dir', '.'],
                    desc='dbt staging views',
                )

        conn = get_pg_conn()
        try:
            dim_counts, dq_active_rules, dims_ready = _check_dims_and_meta(conn)
        finally:
            conn.close()

        if not dims_ready:
            raise RuntimeError(f"Các bảng chiều chưa đạt độ phủ tối thiểu sau prepare: {dim_counts}")

        step.set_metrics(
            details={
                'zones_status': zones_res.get('status'),
                'dq_active_rules': dq_active_rules,
                'rebuilt_dims': rebuilt_dims,
                'dim_counts': dim_counts,
                'dim_total_rows': sum(dim_counts.values()),
            },
        )

    duration = round(time.time() - t0, 2)
    print(
        f"-> [PREPARE OK] run_id={run_id} | DQ rules={dq_active_rules} | "
        f"DimDate={dim_counts['DimDate']}, DimZone={dim_counts['DimZone']} ({duration}s).",
        flush=True,
    )
    return {
        'run_id': run_id,
        'status': 'READY',
        'watermark': watermark,
        'dq_active_rules': dq_active_rules,
        'rebuilt_dims': rebuilt_dims,
        'dim_counts': dim_counts,
        'duration_seconds': duration,
    }


@test
def test_prepare_output(output, *args) -> None:
    assert output is not None and output.get('status') == 'READY', 'backfill_prepare chưa sẵn sàng'
    assert output.get('run_id'), 'Thiếu run_id trong output backfill_prepare'
