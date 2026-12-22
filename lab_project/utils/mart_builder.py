"""Shared dbt BI Pre-Aggregation Mart builder & verifier (schema mart: 5 dims + A1..A7)."""
import json
import os
import subprocess
import time
from pathlib import Path

from lab_project.utils.step_tracker import get_pg_conn, tripkey_bounds_for_dated_file


def resolve_dbt_dir() -> Path:
    root = (
        Path(__file__).resolve().parents[2]
        if '__file__' in globals()
        else (Path('/home/src') if Path('/home/src/lab_project').exists() else Path.cwd())
    )
    return root / 'dbt_project'


def resolve_affected_month_keys(active_files: list[str]) -> list[int]:
    """Return sorted distinct Pickup month_key (0 or YYYYMM) from FactTaxiTrip for active_files."""
    if not active_files:
        return []
    conn = get_pg_conn()
    try:
        month_keys: set[int] = set()
        with conn.cursor() as cur:
            for fname in sorted(set(active_files)):
                bounds = tripkey_bounds_for_dated_file(fname)
                if bounds is not None:
                    lo, hi = bounds
                    cur.execute(
                        """
                        SELECT DISTINCT
                            CASE
                                WHEN f."PickupDateKey" = 0 THEN 0
                                ELSE (f."PickupDateKey" / 100)::int
                            END AS month_key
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
                        SELECT DISTINCT
                            CASE
                                WHEN f."PickupDateKey" = 0 THEN 0
                                ELSE (f."PickupDateKey" / 100)::int
                            END AS month_key
                        FROM dds."FactTaxiTrip" f
                        JOIN meta.file_manifest m ON m.file_id = f."SourceFileID"
                        WHERE m.file_name = %s
                        """,
                        (fname,),
                    )
                for r in cur.fetchall():
                    month_keys.add(int(r[0]))
        return sorted(month_keys)
    finally:
        conn.close()


def collect_mart_row_counts() -> dict[str, int]:
    tables = [
        'dim_month', 'dim_date', 'dim_hour', 'dim_zone', 'dim_route',
        'agg_trip_daily', 'agg_trip_hourly', 'agg_zone_activity',
        'agg_rhythm', 'agg_trip_profile', 'agg_route_monthly', 'agg_payment_monthly',
    ]
    counts: dict[str, int] = {}
    conn = get_pg_conn()
    try:
        with conn.cursor() as cur:
            for tbl in tables:
                cur.execute(f'SELECT COUNT(*) FROM mart."{tbl}"')
                counts[tbl] = int(cur.fetchone()[0])
    finally:
        conn.close()
    return counts


def build_and_test_bi_marts(
    *,
    full_refresh: bool = False,
    month_keys: list[int] | None = None,
) -> dict:
    """Run dbt bi_mart models and run all tag:bi_mart reconciliation tests."""
    dbt_dir = resolve_dbt_dir()
    env = os.environ.copy()
    env['PGOPTIONS'] = (env.get('PGOPTIONS', '') + ' -c jit=off').strip()

    t0 = time.time()
    run_cmd = ['dbt', 'run', '--select', 'tag:bi_mart', '--threads', '1', '--profiles-dir', '.']
    if full_refresh:
        run_cmd.append('--full-refresh')
    elif month_keys:
        run_cmd.extend(['--vars', json.dumps({'mart_month_keys': [int(k) for k in month_keys]})])

    print(f"[MART] Đang chạy: {' '.join(run_cmd)}", flush=True)
    run_res = subprocess.run(run_cmd, cwd=dbt_dir, env=env, capture_output=True, text=True, close_fds=True)
    run_dur = round(time.time() - t0, 2)
    if run_res.returncode != 0:
        tail = ((run_res.stdout or '') + '\n' + (run_res.stderr or ''))[-2000:]
        raise RuntimeError(f"MART_BUILD_FAILED (exit={run_res.returncode}):\n{tail}")

    t1 = time.time()
    test_cmd = ['dbt', 'test', '--select', 'tag:bi_mart', '--threads', '1', '--profiles-dir', '.']
    if (not full_refresh) and month_keys:
        test_cmd.extend(['--vars', json.dumps({'mart_month_keys': [int(k) for k in month_keys]})])
    print(f"[MART] Đang kiểm thử đối soát: {' '.join(test_cmd)}", flush=True)
    test_res = subprocess.run(test_cmd, cwd=dbt_dir, env=env, capture_output=True, text=True, close_fds=True)
    test_dur = round(time.time() - t1, 2)
    if test_res.returncode != 0:
        tail = ((test_res.stdout or '') + '\n' + (test_res.stderr or ''))[-2000:]
        raise RuntimeError(f"MART_TEST_FAILED (exit={test_res.returncode}):\n{tail}")

    row_counts = collect_mart_row_counts()
    total_dur = round(time.time() - t0, 2)
    print(
        f"[MART PASS] run={run_dur}s, test={test_dur}s | "
        f"A1={row_counts['agg_trip_daily']:,}, A2={row_counts['agg_trip_hourly']:,}, "
        f"A3={row_counts['agg_zone_activity']:,}, A4={row_counts['agg_rhythm']:,}, "
        f"A5={row_counts['agg_trip_profile']:,}, A6={row_counts['agg_route_monthly']:,}, "
        f"A7={row_counts['agg_payment_monthly']:,}",
        flush=True,
    )
    return {
        'mode': 'full_refresh' if full_refresh else ('incremental_months' if month_keys else 'incremental_all'),
        'month_keys': [int(k) for k in month_keys] if month_keys else None,
        'run_duration_seconds': run_dur,
        'test_duration_seconds': test_dur,
        'total_duration_seconds': total_dur,
        'row_counts': row_counts,
        'mart_tests_passed': True,
    }
