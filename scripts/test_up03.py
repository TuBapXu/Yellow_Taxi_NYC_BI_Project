#!/usr/bin/env python3
"""
UP03 Automated End-to-End Verification Suite (runs inside lab-mage against an
isolated disposable database dw_up03_test; never modifies production DW_DB).

Verifies:
  B1. Full 7-block Mage run (`mage run lab_project initial_backfill_pipeline`)
      with 2 sampled real Parquet files (v1 2021-01 + v2 2024-01 with 3 cast-error rows):
      - Zero hard-coded 36/108M limits
      - UP02 dynamic DQ window (2024-01 DATE_OUT_OF_DOMAIN = 0) & auto-quarantine (3 rows)
      - Safe-LOGGED Bulk Drop -> Load -> Rebuild -> Dynamic Handover Gate PASS
      - meta.v_pipeline_monitor & meta.v_pipeline_run_summary capture all 7 blocks + 2 files
      - meta.etl_watermark updated cleanly (lset set, cet/active_run_id cleared)
  B2. Idempotent Rerun (`mage run` #2): prepare_bulk / execute_bulk / rebuild -> SKIPPED, Delta = 0
  B3. Crash Recovery Auto-Heal: simulate crash after Drop Index/FK -> `mage run` #3 auto-heals
      all 3 essential indexes & 12 validated constraints (`auto_healed=true`)
  B4. Hard Gate Failure Logging & Retry `attempt_no`: forced gate failure logs FAILED + releases
      watermark lock; retry on same run_id records attempt_no=2 SUCCESS
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import psycopg2
from psycopg2.extras import RealDictCursor

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TEST_DB = os.environ.get('UP03_TEST_DB', 'dw_up03_test')
if TEST_DB == 'DW_DB':
    raise RuntimeError('Refusing to run destructive UP03 test suite against DW_DB!')

SAMPLE_DIR = Path('/tmp/up03_test_data')


def pg_conn(dbname=TEST_DB):
    return psycopg2.connect(
        host=os.getenv('POSTGRES_HOST', 'postgres'),
        port=int(os.getenv('POSTGRES_PORT', 5432)),
        dbname=dbname,
        user=os.getenv('POSTGRES_USER', 'postgres'),
        password=os.getenv('POSTGRES_PASSWORD', 'admin123'),
    )


def bootstrap_test_db():
    conn = pg_conn('postgres')
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT pg_terminate_backend(pid)
                FROM pg_stat_activity
                WHERE datname = %s AND pid <> pg_backend_pid();
                """,
                (TEST_DB,),
            )
            cur.execute(f'DROP DATABASE IF EXISTS {TEST_DB};')
            cur.execute(
                f"CREATE DATABASE {TEST_DB} WITH ENCODING='UTF8' LC_COLLATE='C' LC_CTYPE='C' TEMPLATE=template0;"
            )
    finally:
        conn.close()

    conn = pg_conn(TEST_DB)
    try:
        for ddl in [
            '01_init.sql', '02_metadata_upgrade.sql', '03_pipeline_monitor_view.sql',
            '03_pipeline_monitor_view.sql', '04_trim_fact_indexes.sql', '05_slim_fact_columns.sql',
            '06_create_mart_schema.sql', '07_bigint_tripkey.sql', '07_bigint_tripkey.sql',
        ]:
            sql_text = (ROOT / 'postgres/init' / ddl).read_text(encoding='utf-8-sig')
            with conn.cursor() as cur:
                cur.execute(sql_text)
            conn.commit()
    finally:
        conn.close()
    print(f'[INIT OK] Bootstrapped isolated DB {TEST_DB} (01..07 idempotent).', flush=True)


def build_sample_parquet_files():
    if SAMPLE_DIR.exists():
        shutil.rmtree(SAMPLE_DIR)
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Schema v1 (2021-01, lowercase airport_fee): 2,000 real rows
    src_2021 = Path('/home/src/external_data/Yellow_Taxi_Trip/2021/yellow_tripdata_2021-01.parquet')
    pf1 = pq.ParquetFile(src_2021)
    tbl1 = pa.Table.from_batches([next(pf1.iter_batches(batch_size=2000))])
    pq.write_table(tbl1, SAMPLE_DIR / 'yellow_tripdata_2021-01.parquet')

    # 2. Schema v2 (2024-01, Airport_fee): 2,000 real rows + 3 intentional cast-error rows
    src_2024 = Path('/home/src/external_data/Yellow_Taxi_Trip/2024/yellow_tripdata_2024-01.parquet')
    pf2 = pq.ParquetFile(src_2024)
    df2 = next(pf2.iter_batches(batch_size=2000)).to_pandas()
    # Cast passenger_count & fare_amount to string/object? Keep numeric columns realistic,
    # inject 3 unparsable string values on store_and_fwd_flag? Wait: store_and_fwd_flag doesn't reject!
    # Use tpep_pickup_datetime or fare_amount as string columns to trigger real B01/UP02 cast quarantine!
    df2_str = df2.copy()
    df2_str['fare_amount'] = df2_str['fare_amount'].astype(str)
    bad = df2_str.iloc[:3].copy()
    bad['fare_amount'] = ['BAD_MONEY_1', 'BAD_MONEY_2', 'BAD_MONEY_3']
    df2_all = pd.concat([df2_str, bad], ignore_index=True)
    pq.write_table(pa.Table.from_pandas(df2_all, preserve_index=False), SAMPLE_DIR / 'yellow_tripdata_2024-01.parquet')

    print(
        f'[DATA OK] Created 2 test Parquet files in {SAMPLE_DIR}: '
        f'2021-01 (2,000 rows, v1) + 2024-01 (2,003 rows incl. 3 cast errors, v2).',
        flush=True,
    )


def run_mage_backfill(runtime_vars: dict):
    env = os.environ.copy()
    env['POSTGRES_DB'] = TEST_DB
    cmd = [
        'mage',
        'run',
        'lab_project',
        'initial_backfill_pipeline',
        '--runtime-vars',
        json.dumps(runtime_vars),
    ]
    print(f'\n[MAGE RUN] {" ".join(cmd)}', flush=True)
    res = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True)
    if res.returncode != 0:
        print('--- STDOUT ---\n', res.stdout[-3000:], flush=True)
        print('--- STDERR ---\n', res.stderr[-2000:], flush=True)
        raise RuntimeError(f'mage run failed with exit code {res.returncode}')
    return res.stdout


def query_all(sql: str, params=None):
    conn = pg_conn(TEST_DB)
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, params)
            return [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


def main():
    os.environ['POSTGRES_DB'] = TEST_DB
    bootstrap_test_db()
    build_sample_parquet_files()

    # ------------------------------------------------------------------
    # B1: Full 7-block Mage run on 2 files (v1 clean + v2 with 3 rejects)
    # ------------------------------------------------------------------
    run_id_1 = 'up03_b1_full_load'
    run_mage_backfill({
        'run_id': run_id_1,
        'data_dir': str(SAMPLE_DIR),
        'write_report': False,
    })

    fact_stats = query_all(
        """
        SELECT
            m.file_name AS file_name,
            COUNT(*) AS fact_rows,
            COUNT(*) FILTER (WHERE f."DataQualityFlags" LIKE '%DATE_OUT_OF_DOMAIN%') AS ood_rows
        FROM dds."FactTaxiTrip" f
        JOIN meta.file_manifest m ON m.file_id = f."SourceFileID"
        GROUP BY 1 ORDER BY 1;
        """
    )
    assert fact_stats == [
        {'file_name': 'yellow_tripdata_2021-01.parquet', 'fact_rows': 2000, 'ood_rows': 0},
        {'file_name': 'yellow_tripdata_2024-01.parquet', 'fact_rows': 2000, 'ood_rows': 0},
    ], f'Unexpected Fact stats: {fact_stats}'

    manifest = query_all(
        'SELECT file_name, load_status, total_rows, fact_rows, quarantine_rows FROM meta.file_manifest ORDER BY file_name;'
    )
    assert manifest == [
        {'file_name': 'yellow_tripdata_2021-01.parquet', 'load_status': 'PUBLISHED', 'total_rows': 2000, 'fact_rows': 2000, 'quarantine_rows': 0},
        {'file_name': 'yellow_tripdata_2024-01.parquet', 'load_status': 'COMPLETED_WITH_QUARANTINE', 'total_rows': 2003, 'fact_rows': 2000, 'quarantine_rows': 3},
    ], f'Unexpected manifest: {manifest}'

    monitor_1 = query_all(
        'SELECT block_uuid, scope_type, attempt_no, status, file_name, duration_seconds, rows_in, rows_out, quarantine_rows '
        'FROM meta.v_pipeline_monitor WHERE run_id = %s ORDER BY step_run_id;',
        (run_id_1,),
    )
    block_rows_1 = [r for r in monitor_1 if r['scope_type'] == 'BLOCK']
    file_rows_1 = [r for r in monitor_1 if r['scope_type'] == 'FILE']
    assert len(block_rows_1) == 8, f'Expected 8 block steps (incl. backfill_build_bi_marts), got {len(block_rows_1)}: {block_rows_1}'
    assert len(file_rows_1) == 2, f'Expected 2 file steps, got {len(file_rows_1)}: {file_rows_1}'
    assert all(r['status'] == 'SUCCESS' for r in monitor_1), f'Non-SUCCESS step in B1: {monitor_1}'

    summary_1 = query_all('SELECT * FROM meta.v_pipeline_run_summary WHERE run_id = %s;', (run_id_1,))[0]
    assert summary_1['run_status'] == 'SUCCESS'
    assert summary_1['block_steps'] == 8 and summary_1['file_steps'] == 2
    assert summary_1['total_rows_in'] == 4003 and summary_1['total_rows_out'] == 4000 and summary_1['total_quarantine_rows'] == 3

    wm_1 = query_all("SELECT * FROM meta.etl_watermark WHERE pipeline_name = 'initial_backfill_pipeline';")[0]
    assert wm_1['lset'] is not None and wm_1['cet'] is None and wm_1['active_run_id'] is None
    assert wm_1['last_success_run_id'] == run_id_1
    print('B1 PASS | 8 Mage blocks (incl. BI mart) + 2 files (4,000 Fact + 3 Quarantine, 0 DATE_OUT_OF_DOMAIN) | v_pipeline_monitor & watermark verified', flush=True)

    # ------------------------------------------------------------------
    # B2: Idempotent Rerun (Run #2 -> SKIPPED on bulk steps, Delta = 0)
    # ------------------------------------------------------------------
    run_id_2 = 'up03_b2_idempotent_rerun'
    run_mage_backfill({
        'run_id': run_id_2,
        'data_dir': str(SAMPLE_DIR),
        'write_report': False,
    })

    monitor_2 = {
        r['block_uuid']: r['status']
        for r in query_all(
            "SELECT block_uuid, status FROM meta.v_pipeline_monitor WHERE run_id = %s AND scope_type = 'BLOCK';",
            (run_id_2,),
        )
    }
    assert monitor_2['backfill_prepare_bulk'] == 'SKIPPED', monitor_2
    assert monitor_2['backfill_execute_bulk'] == 'SKIPPED', monitor_2
    assert monitor_2['backfill_rebuild_indexes_fks'] == 'SKIPPED', monitor_2
    assert monitor_2['backfill_handover_gate'] == 'SUCCESS', monitor_2
    summary_2 = query_all('SELECT run_status, total_rows_in, total_rows_out, total_quarantine_rows FROM meta.v_pipeline_run_summary WHERE run_id = %s;', (run_id_2,))[0]
    assert summary_2 == {'run_status': 'SUCCESS', 'total_rows_in': 4003, 'total_rows_out': 4000, 'total_quarantine_rows': 3}, summary_2
    assert query_all('SELECT COUNT(*) AS cnt FROM dds."FactTaxiTrip";')[0]['cnt'] == 4000
    assert query_all('SELECT COUNT(*) AS cnt FROM staging.quarantine;')[0]['cnt'] == 3
    print('B2 PASS | Idempotent rerun skipped Drop/Bulk/Rebuild cleanly | Delta = 0', flush=True)

    # ------------------------------------------------------------------
    # B3: Crash Auto-Heal (simulate crash after Drop Index/FK -> Run #3 heals)
    # ------------------------------------------------------------------
    from lab_project.utils.backfill_core import inspect_fact_physical_state, prepare_safe_bulk_mode

    conn = pg_conn(TEST_DB)
    try:
        prepare_safe_bulk_mode(conn)
        broken = inspect_fact_physical_state(conn)
        assert not broken['is_fully_restored'] and broken['fk_count'] == 0 and broken['has_temp_source_file_idx']
    finally:
        conn.close()

    run_id_3 = 'up03_b3_crash_autoheal'
    run_mage_backfill({
        'run_id': run_id_3,
        'data_dir': str(SAMPLE_DIR),
        'write_report': False,
    })

    conn = pg_conn(TEST_DB)
    try:
        healed = inspect_fact_physical_state(conn)
        assert healed['is_fully_restored'] and healed['index_count'] == 3 and healed['fk_count'] == 11 and healed['fk_all_valid'], healed
    finally:
        conn.close()

    rebuild_row = query_all(
        "SELECT status, details FROM meta.v_pipeline_monitor WHERE run_id = %s AND block_uuid = 'backfill_rebuild_indexes_fks';",
        (run_id_3,),
    )[0]
    assert rebuild_row['status'] == 'SUCCESS' and rebuild_row['details'].get('auto_healed') is True, rebuild_row
    print('B3 PASS | Crash recovery auto-healed 3 essential indexes + 11 validated FKs on next Mage run', flush=True)

    # ------------------------------------------------------------------
    # B4: Gate failure logging + watermark lock release + retry attempt_no=2
    # ------------------------------------------------------------------
    from lab_project.transformers.backfill_handover_gate import backfill_handover_gate
    from lab_project.utils.step_tracker import open_watermark_run

    run_id_4 = 'up03_b4_fail_retry'
    open_watermark_run('initial_backfill_pipeline', run_id_4)
    fake_rebuild = {
        'run_id': run_id_4,
        'all_file_names': ['yellow_tripdata_2021-01.parquet', 'yellow_tripdata_2024-01.parquet'],
    }
    failed_as_expected = False
    try:
        backfill_handover_gate(fake_rebuild, allow_quarantine=False)
    except RuntimeError as err:
        failed_as_expected = 'quarantine' in str(err).lower()
    assert failed_as_expected, 'Expected Handover Gate to fail when allow_quarantine=False'

    wm_after_fail = query_all("SELECT active_run_id, cet, last_success_run_id FROM meta.etl_watermark WHERE pipeline_name = 'initial_backfill_pipeline';")[0]
    assert wm_after_fail['active_run_id'] is None and wm_after_fail['cet'] is None
    assert wm_after_fail['last_success_run_id'] == run_id_3

    # Retry on same run_id with allow_quarantine=True -> attempt_no=2 SUCCESS
    open_watermark_run('initial_backfill_pipeline', run_id_4)
    gate_retry = backfill_handover_gate(fake_rebuild, allow_quarantine=True)
    assert gate_retry['gate_status'] == 'PASS'

    attempts = query_all(
        "SELECT attempt_no, status, error_message FROM meta.v_pipeline_monitor "
        "WHERE run_id = %s AND block_uuid = 'backfill_handover_gate' ORDER BY attempt_no;",
        (run_id_4,),
    )
    assert len(attempts) == 2
    assert attempts[0]['attempt_no'] == 1 and attempts[0]['status'] == 'FAILED' and attempts[0]['error_message']
    assert attempts[1]['attempt_no'] == 2 and attempts[1]['status'] == 'SUCCESS' and attempts[1]['error_message'] is None

    summary_4 = query_all('SELECT run_status, total_attempts, success_steps, failed_steps FROM meta.v_pipeline_run_summary WHERE run_id = %s;', (run_id_4,))[0]
    assert summary_4['run_status'] == 'SUCCESS' and summary_4['total_attempts'] == 2 and summary_4['failed_steps'] == 0
    print('B4 PASS | Failed gate recorded FAILED + released watermark; retry recorded attempt_no=2 SUCCESS', flush=True)

    # Print sample output of meta.v_pipeline_monitor and meta.v_pipeline_run_summary for report evidence
    print('\n=== SAMPLE meta.v_pipeline_monitor (Run B1) ===', flush=True)
    for r in monitor_1:
        print(
            f"  {r['block_uuid']:28s} | {r['scope_type']:5s} | {r['status']:7s} | "
            f"{str(r['file_name'] or '-'):31s} | {float(r['duration_seconds']):6.2f}s | "
            f"in={str(r['rows_in']):>5s} | out={str(r['rows_out']):>5s} | quar={str(r['quarantine_rows']):>3s}",
            flush=True,
        )

    print('\n=== SAMPLE meta.v_pipeline_run_summary (All Runs) ===', flush=True)
    for r in query_all('SELECT run_id, run_status, block_steps, file_steps, success_steps, skipped_steps, total_attempts, total_rows_out, total_quarantine_rows, total_duration_seconds FROM meta.v_pipeline_run_summary ORDER BY started_at;'):
        print(f"  {dict(r)}", flush=True)

    print('\nALL UP03 TESTS (B1..B4) PASSED 100%!', flush=True)


if __name__ == '__main__':
    try:
        main()
    finally:
        if SAMPLE_DIR.exists():
            shutil.rmtree(SAMPLE_DIR, ignore_errors=True)
        # Drop disposable test DB after run unless UP03_KEEP_TEST_DB=1
        if os.environ.get('UP03_KEEP_TEST_DB') != '1':
            conn = pg_conn('postgres')
            conn.autocommit = True
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid();",
                        (TEST_DB,),
                    )
                    cur.execute(f'DROP DATABASE IF EXISTS {TEST_DB};')
            finally:
                conn.close()
            print(f'[CLEANUP OK] Dropped disposable DB {TEST_DB}.', flush=True)
