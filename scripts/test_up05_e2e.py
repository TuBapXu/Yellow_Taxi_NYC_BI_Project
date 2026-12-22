#!/usr/bin/env python3
"""
UP05 Automated End-to-End Integration & Fault-Injection Verification Suite
========================================================================
Runs from the HOST (uses Python 3 stdlib + Docker CLI) against an isolated
disposable database `dw_up05_e2e_test` inside `lab-postgres` and disposable
worker containers (`yellow_taxi_nyc_bi_project-mage`) for real `docker kill`
power-outage drills.

SAFETY GUARANTEES:
  - NEVER touches production `DW_DB`, NEVER kills `lab-postgres` or `lab-mage`.
  - Sets `WRITE_BENCHMARK_CSV=false` so tracked `benchmark_1m.csv` is untouched.
  - Cleans up all disposable containers, temp Parquet fixtures, and `dw_up05_e2e_test`
    in a guaranteed `finally:` block (unless `--keep-db` is passed).

SCENARIOS VERIFIED (E1-E8):
  E1. Multi-File Master Ingestion via real `mage run` (2 files simultaneously:
      v1 2021-01 + v2 2024-01 with 3 cast errors): no TRUNCATE overwrite,
      staging.raw_yellow_trips confirmed LOGGED, 0 false DATE_OUT_OF_DOMAIN on 2024-01,
      PUBLISHED & COMPLETED_WITH_QUARANTINE, LSET advanced & lock released.
  E2. Idempotent Rerun & Quarantine Non-Duplication via real `mage run` #2:
      SKIP_ALREADY_LOADED -> downstream blocks SKIPPED, Delta = 0 on Fact &
      Quarantine, LSET unchanged, watermark lock released.
  E3. Dynamic DQ Rules & Dynamic KPI Metadata (live on `meta` without code edits):
      live threshold change & toggle on `meta.dq_rule_config`, `meta.dq_date_window`,
      evaluation of all 10 `meta.kpi_definition` formulas against Fact + dynamic
      warning threshold alert toggle.
  E4. Real Power Outage #1 (`docker kill` Mid-Staging `PROCESSING`) -> Rollback & Reload:
      SIGKILL disposable worker mid-COPY (`PROCESSING` + `RUNNING` step + `STARTED`
      batch) -> rerun via `mage run` -> rolls back unfinished `PROCESSING` file to
      `PENDING`, closes stuck `RUNNING` step, reloads cleanly to `PUBLISHED`.
  E5. Real Power Outage #2 (`docker kill` Post-Fact / Mid-Audit `FACT_LOADED`) -> Resume at Hard Gate:
      SIGKILL disposable worker after 120,000 rows committed to `dds."FactTaxiTrip"`
      (`FACT_LOADED` + `quality_audit_and_tests` `RUNNING`) -> rerun via `run_master_pipeline.py`
      -> verifies intact Fact+Staging checkpoint, SKIPS export/staging/quarantine/fact blocks,
      preserves original 120,000 Fact rows & LoadBatchID untouched, resumes straight at
      Hard Gate -> PUBLISHED (`Delta = 0`, 0 duplicates, 0 Orphan FKs).
  E6. Intentional Bad Data (Quarantine) & Strict Hard Gate Fail-Safe:
      2 bad cast rows -> quarantined cleanly; forced 1-row Fact drift before Hard Gate
      -> `quality_audit_and_tests` raises `RuntimeError('HARD_GATE_FAILED: ...')`,
      marks `FAILED`, releases watermark lock WITHOUT advancing LSET, protects
      previously published Fact rows; subsequent rerun recovers cleanly.
  E8. Stage-Level Checkpoint Resume Matrix & Self-Healing Fallbacks:
      E8a: Real `docker kill` #3 at `STAGED` (mid-Transform/Fact) -> `mage run` skips
           `export_parquet_chunks` and loads pre-crash Staging rows straight to Fact.
      E8b: Crash at `AUDITED` -> `mage run` skips all 5 heavy blocks and runs Publish only.
      E8c: Corrupt Fact + intact Staging -> auto-downgrades `FACT_LOADED -> STAGED` (still
           skips Parquet reload); wiped Staging -> auto-fallbacks `STAGED -> PENDING`.
  E7. DB Monitor Views (`meta.v_pipeline_monitor` & `meta.v_pipeline_run_summary`)
      & Full Load 7-Block Regression (`scripts/test_up03.py` B1-B4).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Ensure UTF-8 stdout on Windows terminals
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

REPO_ROOT = Path(__file__).resolve().parents[1]
POSTGRES_CONTAINER = os.environ.get('UP05_PG_CONTAINER', 'lab-postgres')
MAGE_CONTAINER = os.environ.get('UP05_MAGE_CONTAINER', 'lab-mage')
WORKER_IMAGE = os.environ.get('UP05_WORKER_IMAGE', 'yellow_taxi_nyc_bi_project-mage')
DOCKER_NETWORK = os.environ.get('UP05_DOCKER_NETWORK', 'yellow_taxi_nyc_bi_project_default')
TEST_DB = os.environ.get('UP05_TEST_DB', 'dw_up05_e2e_test')

if TEST_DB.lower() == 'dw_db':
    raise RuntimeError('SAFETY BLOCK: Refusing to run UP05 E2E suite against production DW_DB!')

FIXTURE_HOST_DIR = REPO_ROOT / '.tmp_up05_test_data'
FIXTURE_CONTAINER_DIR = '/home/src/.tmp_up05_test_data'
REPORTS_DIR = REPO_ROOT / 'reports' / 'up05'
LOGS_DIR = REPORTS_DIR / 'logs'

WORKER_CONTAINERS: list[str] = []
EVIDENCE: dict[str, Any] = {
    'started_at_utc': datetime.now(timezone.utc).isoformat(),
    'test_db': TEST_DB,
    'scenarios': {},
}


def log(msg: str) -> None:
    ts = datetime.now().strftime('%H:%M:%S')
    print(f'[{ts}] {msg}', flush=True)


def run_cmd(
    cmd: list[str],
    *,
    check: bool = True,
    input_text: str | None = None,
    timeout: int | None = None,
) -> subprocess.CompletedProcess:
    try:
        proc = subprocess.run(
            cmd,
            input=input_text,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        out_tail = (exc.stdout or '')[-2000:] if isinstance(exc.stdout, str) else ''
        err_tail = (exc.stderr or '')[-2000:] if isinstance(exc.stderr, str) else ''
        raise RuntimeError(
            f'Command timed out after {timeout}s: {" ".join(cmd)}\n'
            f'--- STDOUT ---\n{out_tail}\n--- STDERR ---\n{err_tail}'
        ) from exc
    if check and proc.returncode != 0:
        raise RuntimeError(
            f'Command failed (rc={proc.returncode}): {" ".join(cmd)}\n'
            f'--- STDOUT ---\n{proc.stdout[-2000:]}\n'
            f'--- STDERR ---\n{proc.stderr[-2000:]}'
        )
    return proc


def psql_exec(sql: str, dbname: str = TEST_DB, *, check: bool = True) -> str:
    proc = run_cmd(
        ['docker', 'exec', '-i', POSTGRES_CONTAINER, 'psql', '-U', 'postgres', '-d', dbname, '-v', 'ON_ERROR_STOP=1'],
        input_text=sql,
        check=check,
    )
    return proc.stdout


def psql_json(sql: str, dbname: str = TEST_DB) -> list[dict[str, Any]]:
    wrapped = (
        "SELECT COALESCE(jsonb_agg(t), '[]'::jsonb)::text "
        f"FROM ({sql.strip().rstrip(';')}) t;"
    )
    proc = run_cmd(
        [
            'docker', 'exec', '-i', POSTGRES_CONTAINER,
            'psql', '-U', 'postgres', '-d', dbname,
            '-v', 'ON_ERROR_STOP=1', '-q', '-t', '-A',
        ],
        input_text=wrapped,
    )
    raw = proc.stdout.strip()
    if not raw:
        return []
    return json.loads(raw)


def psql_scalar(sql: str, dbname: str = TEST_DB) -> Any:
    rows = psql_json(sql, dbname=dbname)
    if not rows:
        return None
    return next(iter(rows[0].values()))


def docker_exec_mage(
    cmd_args: list[str],
    *,
    dbname: str = TEST_DB,
    check: bool = True,
    timeout: int = 600,
) -> subprocess.CompletedProcess:
    cmd = [
        'docker', 'exec',
        '-e', f'POSTGRES_DB={dbname}',
        '-e', 'WRITE_BENCHMARK_CSV=false',
        MAGE_CONTAINER,
        *cmd_args,
    ]
    return run_cmd(cmd, check=check, timeout=timeout)


def get_mage_mounts() -> list[tuple[str, str, bool]]:
    proc = run_cmd(['docker', 'inspect', MAGE_CONTAINER, '--format', '{{json .Mounts}}'])
    mounts = json.loads(proc.stdout)
    res = []
    for m in mounts:
        if m.get('Type') == 'bind':
            res.append((m['Source'], m['Destination'], bool(m.get('RW', True))))
    return res


def spawn_disposable_worker(name: str, cmd_args: list[str]) -> subprocess.Popen:
    # Ensure no leftover container with same name
    run_cmd(['docker', 'rm', '-f', name], check=False)
    WORKER_CONTAINERS.append(name)

    mounts = get_mage_mounts()
    docker_cmd = [
        'docker', 'run',
        '--name', name,
        '--network', DOCKER_NETWORK,
        '-e', 'POSTGRES_HOST=postgres',
        '-e', 'POSTGRES_PORT=5432',
        '-e', f'POSTGRES_DB={TEST_DB}',
        '-e', 'POSTGRES_USER=postgres',
        '-e', 'POSTGRES_PASSWORD=admin123',
        '-e', 'DBT_PROFILES_DIR=/home/src/dbt_project',
        '-e', 'USER_CODE_PATH=/home/src/lab_project',
        '-e', 'MAGE_DATA_DIR=/tmp/up05_mage_data',
        '-e', 'PYTHONPATH=:/home/src',
        '-e', 'WRITE_BENCHMARK_CSV=false',
    ]
    for src, dst, rw in mounts:
        mode = 'rw' if rw else 'ro'
        docker_cmd.extend(['-v', f'{src}:{dst}:{mode}'])

    docker_cmd.append(WORKER_IMAGE)
    docker_cmd.extend(cmd_args)
    return subprocess.Popen(
        docker_cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding='utf-8',
        errors='replace',
    )


def save_log(filename: str, content: str) -> str:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    path = LOGS_DIR / filename
    path.write_text(content, encoding='utf-8')
    return str(path.relative_to(REPO_ROOT)).replace('\\', '/')


def bootstrap_test_db() -> None:
    log(f'Bootstrapping isolated test database {TEST_DB}...')
    psql_exec(
        f"""
        SELECT pg_terminate_backend(pid)
        FROM pg_stat_activity
        WHERE datname = '{TEST_DB}' AND pid <> pg_backend_pid();
        DROP DATABASE IF EXISTS {TEST_DB};
        CREATE DATABASE {TEST_DB} WITH ENCODING='UTF8' LC_COLLATE='C' LC_CTYPE='C' TEMPLATE=template0;
        """,
        dbname='postgres',
    )
    for ddl in ['01_init.sql', '02_metadata_upgrade.sql', '02_metadata_upgrade.sql',
                '03_pipeline_monitor_view.sql', '03_pipeline_monitor_view.sql',
                '04_trim_fact_indexes.sql', '05_slim_fact_columns.sql',
                '06_create_mart_schema.sql', '07_bigint_tripkey.sql', '07_bigint_tripkey.sql']:
        sql_text = (REPO_ROOT / 'postgres' / 'init' / ddl).read_text(encoding='utf-8-sig')
        psql_exec(sql_text, dbname=TEST_DB)
    log(f'[INIT OK] {TEST_DB} initialized (01..07 idempotent).')


def build_fixtures() -> None:
    log('Creating realistic sampled Parquet fixtures from external_data...')
    if FIXTURE_HOST_DIR.exists():
        shutil.rmtree(FIXTURE_HOST_DIR)
    FIXTURE_HOST_DIR.mkdir(parents=True, exist_ok=True)

    py_script = f"""
from pathlib import Path
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

base = Path('{FIXTURE_CONTAINER_DIR}')
for sub in ['batch_a', 'batch_b', 'batch_c', 'batch_d', 'batch_e']:
    (base / sub).mkdir(parents=True, exist_ok=True)

# Batch A file 1: 2021-01 (schema v1_2021_2022), 2,000 real rows
pf1 = pq.ParquetFile('/home/src/external_data/Yellow_Taxi_Trip/2021/yellow_tripdata_2021-01.parquet')
t1 = pa.Table.from_batches([next(pf1.iter_batches(batch_size=2000))])
pq.write_table(t1, base / 'batch_a' / 'yellow_tripdata_2021-01.parquet')

# Batch A file 2: 2024-01 (schema v2_2023), 2,000 real rows + 3 cast-error rows = 2,003 rows
pf2 = pq.ParquetFile('/home/src/external_data/Yellow_Taxi_Trip/2024/yellow_tripdata_2024-01.parquet')
df2 = next(pf2.iter_batches(batch_size=2000)).to_pandas()
df2['fare_amount'] = df2['fare_amount'].astype(str)
bad2 = df2.iloc[:3].copy()
bad2['fare_amount'] = ['BAD_MONEY_1', 'BAD_MONEY_2', 'BAD_MONEY_3']
df2_all = pd.concat([df2, bad2], ignore_index=True)
pq.write_table(pa.Table.from_pandas(df2_all, preserve_index=False), base / 'batch_a' / 'yellow_tripdata_2024-01.parquet')

# Batch B: 2023-12 (schema v2_2023), 120,000 real rows for genuine docker kill power-outage drills
pf3 = pq.ParquetFile('/home/src/external_data/Yellow_Taxi_Trip/2023/yellow_tripdata_2023-12.parquet')
t3 = pa.Table.from_batches([next(pf3.iter_batches(batch_size=120000))])
pq.write_table(t3, base / 'batch_b' / 'yellow_tripdata_2023-12.parquet')

# Batch C: 2023-11 (schema v2_2023), 1,000 real rows + 2 passenger_count cast errors = 1,002 rows
pf4 = pq.ParquetFile('/home/src/external_data/Yellow_Taxi_Trip/2023/yellow_tripdata_2023-11.parquet')
df4 = next(pf4.iter_batches(batch_size=1000)).to_pandas()
df4['passenger_count'] = df4['passenger_count'].map(lambda x: None if pd.isna(x) else str(int(x)))
bad4 = df4.iloc[:2].copy()
bad4['passenger_count'] = ['BAD_PAX_1', 'BAD_PAX_2']
df4_all = pd.concat([df4, bad4], ignore_index=True)
pq.write_table(pa.Table.from_pandas(df4_all, preserve_index=False), base / 'batch_c' / 'yellow_tripdata_2023-11.parquet')

# Batch D: 2022-01 (schema v1_2021_2022), 40,000 real rows for real docker kill at STAGED checkpoint
pf5 = pq.ParquetFile('/home/src/external_data/Yellow_Taxi_Trip/2022/yellow_tripdata_2022-01.parquet')
t5 = pa.Table.from_batches([next(pf5.iter_batches(batch_size=40000))])
pq.write_table(t5, base / 'batch_d' / 'yellow_tripdata_2022-01.parquet')

# Batch E: 2022-02 (schema v1_2021_2022), 500 real rows for AUDITED resume & corrupt-checkpoint fallback drills
pf6 = pq.ParquetFile('/home/src/external_data/Yellow_Taxi_Trip/2022/yellow_tripdata_2022-02.parquet')
t6 = pa.Table.from_batches([next(pf6.iter_batches(batch_size=500))])
pq.write_table(t6, base / 'batch_e' / 'yellow_tripdata_2022-02.parquet')

print('FIXTURES_READY: batch_a=(2000+2003), batch_b=(120000), batch_c=(1002), batch_d=(40000), batch_e=(500)')
"""
    res = docker_exec_mage(['python', '-c', py_script])
    log(f'[DATA OK] {res.stdout.strip()}')


def count_orphan_fks() -> int:
    return int(psql_scalar("""
        SELECT COUNT(*) FROM dds."FactTaxiTrip" f
        WHERE NOT EXISTS (SELECT 1 FROM dds."DimDate" d WHERE d."DateKey" = f."PickupDateKey")
           OR NOT EXISTS (SELECT 1 FROM dds."DimDate" d WHERE d."DateKey" = f."DropoffDateKey")
           OR NOT EXISTS (SELECT 1 FROM dds."DimTime" d WHERE d."TimeKey" = f."PickupTimeKey")
           OR NOT EXISTS (SELECT 1 FROM dds."DimTime" d WHERE d."TimeKey" = f."DropoffTimeKey")
           OR NOT EXISTS (SELECT 1 FROM dds."DimZone" d WHERE d."ZoneKey" = f."PickupZoneKey")
           OR NOT EXISTS (SELECT 1 FROM dds."DimZone" d WHERE d."ZoneKey" = f."DropoffZoneKey")
           OR NOT EXISTS (SELECT 1 FROM dds."DimVendor" d WHERE d."VendorKey" = f."VendorKey")
           OR NOT EXISTS (SELECT 1 FROM dds."DimPaymentType" d WHERE d."PaymentTypeKey" = f."PaymentTypeKey")
           OR NOT EXISTS (SELECT 1 FROM dds."DimRateCode" d WHERE d."RateCodeKey" = f."RateCodeKey")
           OR NOT EXISTS (SELECT 1 FROM dds."DimPassengerGroup" d WHERE d."PassengerGroupKey" = f."PassengerGroupKey")
           OR NOT EXISTS (SELECT 1 FROM dds."DimDistanceBand" d WHERE d."DistanceBandKey" = f."DistanceBandKey")
    """))


def get_watermark(pipeline_name: str = 'master_etl_pipeline') -> dict[str, Any]:
    rows = psql_json(f"""
        SELECT pipeline_name, lset, cet, active_run_id, last_success_run_id, updated_at
        FROM meta.etl_watermark
        WHERE pipeline_name = '{pipeline_name}'
    """)
    return rows[0] if rows else {}


# =============================================================================
# E1: Multi-file Master Ingestion (2 new files simultaneously via real mage run)
# =============================================================================
def scenario_e1_multifile_mage_run() -> None:
    log('\n=== [E1] MULTI-FILE MASTER INGESTION (2 FILES SIMULTANEOUSLY VIA MAGE RUN) ===')
    t0 = time.time()
    runtime_vars = json.dumps({
        'data_dir': f'{FIXTURE_CONTAINER_DIR}/batch_a',
        'file_pattern': 'yellow_tripdata_*.parquet',
        'batch_size': 500,
    })
    proc = docker_exec_mage([
        'mage', 'run', 'lab_project', 'master_etl_pipeline',
        '--runtime-vars', runtime_vars,
    ])
    dur = round(time.time() - t0, 2)
    log_path = save_log('e1_multifile_mage_run.log', proc.stdout + '\n' + proc.stderr)

    manifest = psql_json("""
        SELECT file_name, source_schema_version, total_rows, staged_rows, fact_rows,
               quarantine_rows, load_status
        FROM meta.file_manifest
        ORDER BY file_name
    """)
    by_file = {r['file_name']: r for r in manifest}
    assert set(by_file.keys()) == {
        'yellow_tripdata_2021-01.parquet',
        'yellow_tripdata_2024-01.parquet',
    }, f'Unexpected manifest files: {manifest}'
    assert by_file['yellow_tripdata_2021-01.parquet']['load_status'] == 'PUBLISHED', by_file
    assert by_file['yellow_tripdata_2021-01.parquet']['fact_rows'] == 2000, by_file
    assert by_file['yellow_tripdata_2021-01.parquet']['quarantine_rows'] == 0, by_file
    assert by_file['yellow_tripdata_2024-01.parquet']['load_status'] == 'COMPLETED_WITH_QUARANTINE', by_file
    assert by_file['yellow_tripdata_2024-01.parquet']['fact_rows'] == 2000, by_file
    assert by_file['yellow_tripdata_2024-01.parquet']['quarantine_rows'] == 3, by_file

    fact_stats = psql_json("""
        SELECT m.file_name AS "SourceFileName", COUNT(*) AS rows, COUNT(DISTINCT f."TripKey") AS distinct_trips,
               COUNT(*) FILTER (WHERE f."DataQualityFlags" LIKE '%DATE_OUT_OF_DOMAIN%') AS date_ood_rows
        FROM dds."FactTaxiTrip" f
        JOIN meta.file_manifest m ON m.file_id = f."SourceFileID"
        GROUP BY 1 ORDER BY 1
    """)
    fact_map = {r['SourceFileName']: r for r in fact_stats}
    assert fact_map['yellow_tripdata_2021-01.parquet']['rows'] == 2000
    assert fact_map['yellow_tripdata_2024-01.parquet']['rows'] == 2000
    assert fact_map['yellow_tripdata_2024-01.parquet']['date_ood_rows'] == 0, (
        f'2024-01 still has false DATE_OUT_OF_DOMAIN flags! {fact_map}'
    )
    assert sum(r['rows'] for r in fact_stats) == sum(r['distinct_trips'] for r in fact_stats) == 4000
    orphans = count_orphan_fks()
    assert orphans == 0, f'Expected 0 orphan FKs, got {orphans}'

    quar_rows = psql_json("""
        SELECT source_file_name, source_row_number, quarantine_reason
        FROM staging.quarantine
        ORDER BY source_file_name, source_row_number
    """)
    assert len(quar_rows) == 3, f'Expected 3 quarantine rows, got {quar_rows}'

    wm = get_watermark('master_etl_pipeline')
    assert wm['lset'] is not None, f'LSET not updated: {wm}'
    assert wm['cet'] is None and wm['active_run_id'] is None, f'Watermark lock not released: {wm}'
    assert wm['last_success_run_id'] is not None, wm

    steps = psql_json(f"""
        SELECT run_id, block_uuid, status, rows_in, rows_out, quarantine_rows, duration_seconds
        FROM meta.v_pipeline_monitor
        WHERE pipeline_name = 'master_etl_pipeline'
          AND run_id = '{wm['last_success_run_id']}'
        ORDER BY step_run_id
    """)
    step_blocks = [s['block_uuid'] for s in steps]
    expected_blocks = [
        'recover_stale_batches', 'scan_parquet_manifest', 'export_parquet_chunks',
        'dbt_staging_and_dims', 'load_quarantine', 'dbt_fact_incremental',
        'quality_audit_and_tests', 'dbt_build_bi_marts', 'record_benchmark_metrics',
    ]
    assert step_blocks == expected_blocks, f'Block sequence mismatch: {step_blocks}'
    assert all(s['status'] == 'SUCCESS' for s in steps), f'Not all steps SUCCESS: {steps}'

    stg_relp = psql_scalar("SELECT relpersistence FROM pg_class WHERE oid = 'staging.raw_yellow_trips'::regclass")
    assert stg_relp == 'p', f'Expected staging.raw_yellow_trips LOGGED (p), got {stg_relp}'

    EVIDENCE['scenarios']['E1_multifile_mage_run'] = {
        'status': 'PASS',
        'duration_seconds': dur,
        'log_file': log_path,
        'run_id': wm['last_success_run_id'],
        'staging_relpersistence': stg_relp,
        'manifest': manifest,
        'fact_by_file': fact_stats,
        'quarantine_rows': quar_rows,
        'orphaned_fks': orphans,
        'watermark': wm,
        'monitor_steps': steps,
    }
    log(f'[E1 PASS] 2 files loaded simultaneously (4,000 Fact, 3 Quarantine, 0 false 2024-01 OOD, 0 Orphans) in {dur}s.')


# =============================================================================
# E2: Idempotent Rerun & Quarantine Non-Duplication
# =============================================================================
def scenario_e2_idempotent_rerun() -> None:
    log('\n=== [E2] IDEMPOTENT RERUN & QUARANTINE NON-DUPLICATION ===')
    t0 = time.time()
    wm_before = get_watermark('master_etl_pipeline')
    fact_before = int(psql_scalar('SELECT COUNT(*) FROM dds."FactTaxiTrip"'))
    quar_before = int(psql_scalar('SELECT COUNT(*) FROM staging.quarantine'))

    runtime_vars = json.dumps({
        'data_dir': f'{FIXTURE_CONTAINER_DIR}/batch_a',
        'file_pattern': 'yellow_tripdata_*.parquet',
        'batch_size': 500,
    })
    proc = docker_exec_mage([
        'mage', 'run', 'lab_project', 'master_etl_pipeline',
        '--runtime-vars', runtime_vars,
    ])
    log_path = save_log('e2_idempotent_rerun.log', proc.stdout + '\n' + proc.stderr)

    # Also invoke quarantine macro directly a second time to verify strict non-duplication
    q_proc = docker_exec_mage([
        'bash', '-lc', 'cd /home/src/dbt_project && dbt run-operation refresh_quarantine_for_staged_files'
    ])
    dur = round(time.time() - t0, 2)

    wm_after = get_watermark('master_etl_pipeline')
    fact_after = int(psql_scalar('SELECT COUNT(*) FROM dds."FactTaxiTrip"'))
    quar_after = int(psql_scalar('SELECT COUNT(*) FROM staging.quarantine'))

    assert fact_after == fact_before == 4000, f'Fact Delta != 0: {fact_before} -> {fact_after}'
    assert quar_after == quar_before == 3, f'Quarantine duplicated: {quar_before} -> {quar_after}'
    assert wm_after['lset'] == wm_before['lset'], f'LSET changed on idempotent skip: {wm_before} -> {wm_after}'
    assert wm_after['cet'] is None and wm_after['active_run_id'] is None, f'Lock leaked on skip: {wm_after}'

    # Verify latest run_id recorded SKIPPED on downstream blocks
    latest_run = psql_json("""
        SELECT run_id, run_status, block_steps, success_steps, skipped_steps, failed_steps
        FROM meta.v_pipeline_run_summary
        WHERE pipeline_name = 'master_etl_pipeline'
        ORDER BY started_at DESC LIMIT 1
    """)[0]
    assert latest_run['run_id'] != wm_before['last_success_run_id']
    assert latest_run['skipped_steps'] == 7, f'Expected 7 SKIPPED blocks on rerun (incl. dbt_build_bi_marts), got {latest_run}'
    assert latest_run['failed_steps'] == 0, latest_run

    EVIDENCE['scenarios']['E2_idempotent_rerun'] = {
        'status': 'PASS',
        'duration_seconds': dur,
        'log_file': log_path,
        'fact_delta': fact_after - fact_before,
        'quarantine_delta': quar_after - quar_before,
        'lset_unchanged': wm_after['lset'] == wm_before['lset'],
        'watermark_after': wm_after,
        'rerun_summary': latest_run,
        'quarantine_rerun_tail': q_proc.stdout.strip().splitlines()[-4:],
    }
    log(f'[E2 PASS] Idempotent rerun: Delta=0 (Fact=4,000, Quarantine=3), 7 blocks SKIPPED, LSET unchanged in {dur}s.')


# =============================================================================
# E3: Dynamic DQ Rule & Dynamic KPI Metadata (Live changes without code edits)
# =============================================================================
def scenario_e3_dynamic_dq_and_kpi() -> None:
    log('\n=== [E3] DYNAMIC DQ RULES & DYNAMIC KPI METADATA (LIVE ON META) ===')
    t0 = time.time()

    # Part A: Dynamic DQ Rule config live reaction on staging.stg_trips_flagged
    dw_2021 = psql_json("SELECT * FROM meta.dq_date_window('2021-01-01')")[0]
    dw_2024 = psql_json("SELECT * FROM meta.dq_date_window('2024-01-01')")[0]
    assert dw_2021['domain_start'] == '2020-12-31' and dw_2021['domain_end'] == '2024-01-01', dw_2021
    assert dw_2024['domain_start'] == '2023-12-31' and dw_2024['domain_end'] == '2024-02-01', dw_2024

    def query_dist_stats() -> dict[str, int]:
        return psql_json("""
            SELECT
                COUNT(*) FILTER (WHERE data_quality_flags LIKE '%DISTANCE_OUTLIER%') AS outlier_rows,
                COUNT(*) FILTER (WHERE NOT is_distance_usable) AS unusable_distance_rows
            FROM staging.stg_trips_flagged
        """)[0]

    base_stats = query_dist_stats()
    try:
        # 1. Lower threshold 100 -> 1 mile live in meta.dq_rule_config
        psql_exec("""
            UPDATE meta.dq_rule_config
            SET params = '{"max_miles": 1}'::jsonb
            WHERE rule_code = 'DISTANCE_OUTLIER' AND is_active;
        """)
        tight_stats = query_dist_stats()
        assert tight_stats['outlier_rows'] > base_stats['outlier_rows'], (
            f'Expected DISTANCE_OUTLIER to jump when max_miles=1: base={base_stats}, tight={tight_stats}'
        )
        assert tight_stats['unusable_distance_rows'] > base_stats['unusable_distance_rows']

        # 2. Disable DISTANCE_OUTLIER live
        psql_exec("""
            UPDATE meta.dq_rule_config
            SET is_active = FALSE
            WHERE rule_code = 'DISTANCE_OUTLIER' AND rule_version = 'v1.2';
        """)
        disabled_stats = query_dist_stats()
        assert disabled_stats['outlier_rows'] == 0, f'Rule disabled but still flagged: {disabled_stats}'
    finally:
        # Always restore exact baseline config
        psql_exec("""
            UPDATE meta.dq_rule_config
            SET is_active = TRUE, params = '{"max_miles": 100}'::jsonb
            WHERE rule_code = 'DISTANCE_OUTLIER' AND rule_version = 'v1.2';
        """)

    restored_stats = query_dist_stats()
    assert restored_stats == base_stats, f'Restore mismatch: {restored_stats} != {base_stats}'

    # Part B: Evaluate all 10 active KPIs from meta.kpi_definition directly on FactTaxiTrip
    kpis = psql_json("""
        SELECT kpi_code, kpi_name, formula, filter_spec, unit, warning_operator, warning_value
        FROM meta.kpi_definition
        WHERE is_active
        ORDER BY kpi_code
    """)
    assert len(kpis) == 10, f'Expected 10 active KPIs, got {len(kpis)}'

    kpi_results = {}
    for k in kpis:
        where_clauses = []
        join_payment = False
        for col, cond in (k['filter_spec'] or {}).items():
            if col == 'IsElectronicTipObservable':
                join_payment = True
                where_clauses.append(f'p."IsElectronicTipObservable" = {str(bool(cond)).upper()}')
            elif isinstance(cond, dict) and 'ne' in cond:
                where_clauses.append(f'f."{col}" <> {int(cond["ne"])}')
            elif isinstance(cond, dict) and 'gt' in cond:
                where_clauses.append(f'f."{col}" > {cond["gt"]}')
            elif isinstance(cond, bool):
                where_clauses.append(f'f."{col}" = {str(cond).upper()}')
            else:
                where_clauses.append(f'f."{col}" = \'{cond}\'')
        join_sql = 'LEFT JOIN dds."DimPaymentType" p ON f."PaymentTypeKey" = p."PaymentTypeKey"' if join_payment else ''
        where_sql = ('WHERE ' + ' AND '.join(where_clauses)) if where_clauses else ''
        val = psql_scalar(f"""
            SELECT ROUND(({k['formula']})::numeric, 6) AS kpi_val
            FROM dds."FactTaxiTrip" f
            {join_sql}
            {where_sql}
        """)
        kpi_results[k['kpi_code']] = {
            'name': k['kpi_name'],
            'unit': k['unit'],
            'value': float(val) if val is not None else None,
        }

    assert kpi_results['TRIPS_GROSS']['value'] == 4000.0, kpi_results
    assert kpi_results['REVENUE_USABLE']['value'] > 0, kpi_results
    assert kpi_results['AVG_FARE']['value'] > 0, kpi_results
    assert 0.0 <= kpi_results['TIP_RATE']['value'] <= 1.0, kpi_results
    assert 0.0 < kpi_results['DQ_ISSUE_RATE']['value'] < 1.0, kpi_results
    assert kpi_results['AVG_DISTANCE']['value'] > 0, kpi_results
    assert kpi_results['AVG_DURATION']['value'] > 0, kpi_results
    assert kpi_results['AVG_SPEED']['value'] > 0, kpi_results
    assert kpi_results['AVG_PASSENGERS']['value'] >= 1.0, kpi_results

    # Part C: Dynamic KPI warning threshold toggle on meta.kpi_definition
    dq_val = kpi_results['DQ_ISSUE_RATE']['value']
    try:
        psql_exec("""
            UPDATE meta.kpi_definition
            SET warning_operator = '>', warning_value = 0.001
            WHERE kpi_code = 'DQ_ISSUE_RATE' AND is_active;
        """)
        alert_low = psql_json(f"""
            SELECT warning_operator, warning_value,
                   CASE warning_operator
                       WHEN '>' THEN ({dq_val} > warning_value)
                       ELSE FALSE
                   END AS is_alert
            FROM meta.kpi_definition
            WHERE kpi_code = 'DQ_ISSUE_RATE' AND is_active
        """)[0]
        assert alert_low['is_alert'] is True, alert_low

        psql_exec("""
            UPDATE meta.kpi_definition
            SET warning_operator = '>', warning_value = 0.99
            WHERE kpi_code = 'DQ_ISSUE_RATE' AND is_active;
        """)
        alert_high = psql_json(f"""
            SELECT warning_operator, warning_value,
                   CASE warning_operator
                       WHEN '>' THEN ({dq_val} > warning_value)
                       ELSE FALSE
                   END AS is_alert
            FROM meta.kpi_definition
            WHERE kpi_code = 'DQ_ISSUE_RATE' AND is_active
        """)[0]
        assert alert_high['is_alert'] is False, alert_high
    finally:
        psql_exec("""
            UPDATE meta.kpi_definition
            SET warning_operator = NULL, warning_value = NULL
            WHERE kpi_code = 'DQ_ISSUE_RATE' AND is_active;
        """)

    dur = round(time.time() - t0, 2)
    EVIDENCE['scenarios']['E3_dynamic_dq_and_kpi'] = {
        'status': 'PASS',
        'duration_seconds': dur,
        'date_window_2021_01': dw_2021,
        'date_window_2024_01': dw_2024,
        'dq_distance_outlier_transition': {
            'baseline_100mi': base_stats,
            'tightened_1mi': tight_stats,
            'disabled': disabled_stats,
            'restored_100mi': restored_stats,
        },
        'kpi_evaluations': kpi_results,
        'kpi_warning_toggle': {'threshold_0_001_alert': alert_low['is_alert'], 'threshold_0_99_alert': alert_high['is_alert']},
    }
    log(
        f'[E3 PASS] Dynamic DQ (100mi={base_stats["outlier_rows"]} -> 1mi={tight_stats["outlier_rows"]} -> '
        f'off={disabled_stats["outlier_rows"]} -> restored={restored_stats["outlier_rows"]}) & '
        f'10/10 KPIs + dynamic warning alert verified in {dur}s.'
    )


# =============================================================================
# E4: Real Power Outage #1 (docker kill Mid-Staging) & Auto-Recovery
# =============================================================================
def scenario_e4_docker_kill_mid_staging() -> None:
    log('\n=== [E4] REAL POWER OUTAGE #1 (docker kill MID-STAGING) & AUTO-RECOVERY ===')
    t0 = time.time()
    wm_before = get_watermark('master_etl_pipeline')
    cname = 'up05-worker-kill-staging'

    proc = spawn_disposable_worker(cname, [
        'python', '-u', '/home/src/scripts/run_master_pipeline.py',
        'yellow_tripdata_2023-12.parquet',
        '--data-dir', f'{FIXTURE_CONTAINER_DIR}/batch_b',
        '--batch-size', '2000',
    ])

    caught = False
    deadline = time.time() + 90
    while time.time() < deadline:
        rows = psql_json("""
            SELECT m.load_status, m.current_batch_id,
                   (SELECT COUNT(*) FROM meta.pipeline_step_run s
                    WHERE s.pipeline_name = 'master_etl_pipeline'
                      AND s.block_uuid = 'export_parquet_chunks'
                      AND s.status = 'RUNNING') AS running_export_steps
            FROM meta.file_manifest m
            WHERE m.file_name = 'yellow_tripdata_2023-12.parquet'
        """)
        if rows and rows[0]['load_status'] == 'PROCESSING' and int(rows[0]['running_export_steps']) >= 1:
            time.sleep(0.5)  # let COPY stream chunks mid-flight
            log(f'  -> Detected mid-Staging state ({rows[0]}) -> executing REAL `docker kill {cname}`!')
            run_cmd(['docker', 'kill', cname])
            caught = True
            break
        if proc.poll() is not None:
            break
        time.sleep(0.25)

    worker_out, _ = proc.communicate(timeout=30)
    assert caught, f'Failed to catch mid-Staging PROCESSING state! Worker output:\n{worker_out[-2000:]}'

    insp = json.loads(run_cmd(['docker', 'inspect', cname, '--format', '{{json .State}}']).stdout)
    run_cmd(['docker', 'rm', '-f', cname], check=False)
    assert insp['Running'] is False and int(insp['ExitCode']) == 137, f'Unexpected kill inspect: {insp}'

    # Capture crash state BEFORE recovery
    crash_manifest = psql_json("""
        SELECT file_name, load_status, current_batch_id, staged_rows, fact_rows
        FROM meta.file_manifest WHERE file_name = 'yellow_tripdata_2023-12.parquet'
    """)[0]
    crashed_batch_id = crash_manifest['current_batch_id']
    crash_batch = psql_json(f"""
        SELECT batch_id, batch_status, processed_records
        FROM meta.batch_log WHERE batch_id = '{crashed_batch_id}'
    """)[0]
    crash_running_steps = psql_json("""
        SELECT step_run_id, run_id, block_uuid, status, finished_at
        FROM meta.pipeline_step_run
        WHERE pipeline_name = 'master_etl_pipeline' AND status = 'RUNNING'
    """)
    crash_wm = get_watermark('master_etl_pipeline')
    crash_fact_2312 = int(psql_scalar("""
        SELECT COUNT(*) FROM dds."FactTaxiTrip" f
        JOIN meta.file_manifest m ON m.file_id = f."SourceFileID"
        WHERE m.file_name = 'yellow_tripdata_2023-12.parquet'
    """))

    assert crash_manifest['load_status'] == 'PROCESSING', crash_manifest
    assert crash_batch['batch_status'] == 'STARTED', crash_batch
    assert len(crash_running_steps) >= 1, crash_running_steps
    assert crash_wm['active_run_id'] is not None and crash_wm['lset'] == wm_before['lset'], crash_wm
    assert crash_fact_2312 == 0, crash_fact_2312

    log('  -> Crash state verified (ExitCode=137, PROCESSING, STARTED batch, stuck RUNNING step). Triggering recovery via `mage run`...')
    runtime_vars = json.dumps({
        'data_dir': f'{FIXTURE_CONTAINER_DIR}/batch_b',
        'file_pattern': 'yellow_tripdata_2023-12.parquet',
        'batch_size': 20000,
    })
    rec_proc = docker_exec_mage([
        'mage', 'run', 'lab_project', 'master_etl_pipeline',
        '--runtime-vars', runtime_vars,
    ])
    log_path = save_log(
        'e4_docker_kill_mid_staging.log',
        '=== CRASHED WORKER STDOUT ===\n' + worker_out + '\n=== RECOVERY MAGE RUN ===\n' + rec_proc.stdout + '\n' + rec_proc.stderr,
    )

    # Verify post-recovery state
    after_manifest = psql_json("""
        SELECT file_name, load_status, current_batch_id, staged_rows, fact_rows, quarantine_rows
        FROM meta.file_manifest WHERE file_name = 'yellow_tripdata_2023-12.parquet'
    """)[0]
    after_old_batch = psql_json(f"""
        SELECT batch_id, batch_status, error_message
        FROM meta.batch_log WHERE batch_id = '{crashed_batch_id}'
    """)[0]
    still_running = int(psql_scalar("""
        SELECT COUNT(*) FROM meta.pipeline_step_run
        WHERE pipeline_name = 'master_etl_pipeline' AND status = 'RUNNING'
    """))
    old_step_after = psql_json(f"""
        SELECT step_run_id, status, error_message
        FROM meta.pipeline_step_run
        WHERE step_run_id = {int(crash_running_steps[0]['step_run_id'])}
    """)[0]
    rec_step = psql_json("""
        SELECT run_id, status, rows_out, details
        FROM meta.pipeline_step_run
        WHERE pipeline_name = 'master_etl_pipeline' AND block_uuid = 'recover_stale_batches'
        ORDER BY step_run_id DESC LIMIT 1
    """)[0]
    fact_2312 = int(psql_scalar("""
        SELECT COUNT(*) FROM dds."FactTaxiTrip" f
        JOIN meta.file_manifest m ON m.file_id = f."SourceFileID"
        WHERE m.file_name = 'yellow_tripdata_2023-12.parquet'
    """))
    distinct_2312 = int(psql_scalar("""
        SELECT COUNT(DISTINCT f."TripKey") FROM dds."FactTaxiTrip" f
        JOIN meta.file_manifest m ON m.file_id = f."SourceFileID"
        WHERE m.file_name = 'yellow_tripdata_2023-12.parquet'
    """))
    orphans = count_orphan_fks()
    wm_after = get_watermark('master_etl_pipeline')

    assert after_manifest['load_status'] == 'PUBLISHED', after_manifest
    assert after_manifest['staged_rows'] == 120000 and after_manifest['fact_rows'] == 120000, after_manifest
    assert after_old_batch['batch_status'] == 'FAILED', after_old_batch
    assert still_running == 0, f'Orphaned RUNNING steps left: {still_running}'
    assert old_step_after['status'] == 'FAILED', old_step_after
    assert int(rec_step['details']['closed_running_steps']) >= 1, rec_step
    assert any(r['file_name'] == 'yellow_tripdata_2023-12.parquet' for r in rec_step['details']['recovered_files']), rec_step
    assert fact_2312 == distinct_2312 == 120000, f'Fact mismatch: {fact_2312} / {distinct_2312}'
    assert orphans == 0, f'Orphan FKs: {orphans}'
    assert wm_after['lset'] > wm_before['lset'] and wm_after['active_run_id'] is None, wm_after

    dur = round(time.time() - t0, 2)
    EVIDENCE['scenarios']['E4_docker_kill_mid_staging'] = {
        'status': 'PASS',
        'duration_seconds': dur,
        'log_file': log_path,
        'kill_exit_code': int(insp['ExitCode']),
        'crash_state': {
            'manifest': crash_manifest,
            'batch_log': crash_batch,
            'stuck_running_steps': crash_running_steps,
            'fact_rows_2023_12': crash_fact_2312,
        },
        'recovery_state': {
            'recover_step': rec_step,
            'old_batch_after': after_old_batch,
            'old_step_after': old_step_after,
            'manifest_after': after_manifest,
            'fact_rows_2023_12': fact_2312,
            'duplicates': fact_2312 - distinct_2312,
            'orphaned_fks': orphans,
            'watermark_after': wm_after,
        },
    }
    log(f'[E4 PASS] Mid-Staging docker kill (exit=137) auto-recovered -> 120,000 rows PUBLISHED (Delta=0, 0 Orphans) in {dur}s.')


# =============================================================================
# E5: Real Power Outage #2 (docker kill Post-Fact-Write / Mid-Audit) & Recovery
# =============================================================================
def scenario_e5_docker_kill_post_fact() -> None:
    log('\n=== [E5] REAL POWER OUTAGE #2 (docker kill AFTER FACT WRITE / MID-AUDIT) & RECOVERY ===')
    t0 = time.time()

    # Reset 2023-12 back to PENDING so we execute a clean full Fact write and kill right at FACT_LOADED
    psql_exec("""
        DELETE FROM dds."FactTaxiTrip"
        WHERE "SourceFileID" IN (
            SELECT file_id FROM meta.file_manifest WHERE file_name = 'yellow_tripdata_2023-12.parquet'
        );
        DELETE FROM staging.raw_yellow_trips WHERE source_file_name = 'yellow_tripdata_2023-12.parquet';
        UPDATE meta.file_manifest
        SET load_status = 'PENDING', current_batch_id = NULL, staged_rows = 0, fact_rows = 0, quarantine_rows = 0
        WHERE file_name = 'yellow_tripdata_2023-12.parquet';
    """)
    wm_before = get_watermark('master_etl_pipeline')
    cname = 'up05-worker-kill-fact'

    proc = spawn_disposable_worker(cname, [
        'python', '-u', '/home/src/scripts/run_master_pipeline.py',
        'yellow_tripdata_2023-12.parquet',
        '--data-dir', f'{FIXTURE_CONTAINER_DIR}/batch_b',
        '--batch-size', '25000',
    ])

    caught = False
    deadline = time.time() + 180
    while time.time() < deadline:
        rows = psql_json("""
            SELECT m.load_status, m.current_batch_id, m.fact_rows,
                   (SELECT COUNT(*) FROM meta.pipeline_step_run s
                    WHERE s.pipeline_name = 'master_etl_pipeline'
                      AND s.block_uuid = 'quality_audit_and_tests'
                      AND s.status = 'RUNNING') AS running_audit_steps
            FROM meta.file_manifest m
            WHERE m.file_name = 'yellow_tripdata_2023-12.parquet'
        """)
        if rows and rows[0]['load_status'] == 'FACT_LOADED' and int(rows[0]['running_audit_steps']) >= 1:
            log(f'  -> Detected post-Fact-write / mid-Audit state ({rows[0]}) -> executing REAL `docker kill {cname}`!')
            run_cmd(['docker', 'kill', cname])
            caught = True
            break
        if proc.poll() is not None:
            break
        time.sleep(0.25)

    worker_out, _ = proc.communicate(timeout=30)
    assert caught, f'Failed to catch FACT_LOADED + running audit state! Worker output:\n{worker_out[-2500:]}'

    insp = json.loads(run_cmd(['docker', 'inspect', cname, '--format', '{{json .State}}']).stdout)
    run_cmd(['docker', 'rm', '-f', cname], check=False)
    assert insp['Running'] is False and int(insp['ExitCode']) == 137, f'Unexpected kill inspect: {insp}'

    crash_manifest = psql_json("""
        SELECT file_name, load_status, current_batch_id, staged_rows, fact_rows
        FROM meta.file_manifest WHERE file_name = 'yellow_tripdata_2023-12.parquet'
    """)[0]
    crashed_batch_id = crash_manifest['current_batch_id']
    crash_fact_2312 = int(psql_scalar("""
        SELECT COUNT(*) FROM dds."FactTaxiTrip" f
        JOIN meta.file_manifest m ON m.file_id = f."SourceFileID"
        WHERE m.file_name = 'yellow_tripdata_2023-12.parquet'
    """))
    crash_stg_2312 = int(psql_scalar("""
        SELECT COUNT(*) FROM staging.raw_yellow_trips WHERE source_file_name = 'yellow_tripdata_2023-12.parquet'
    """))
    crash_running_steps = psql_json("""
        SELECT step_run_id, run_id, block_uuid, status
        FROM meta.pipeline_step_run
        WHERE pipeline_name = 'master_etl_pipeline' AND status = 'RUNNING'
    """)
    crash_wm = get_watermark('master_etl_pipeline')

    assert crash_manifest['load_status'] == 'FACT_LOADED', crash_manifest
    assert crash_fact_2312 == 120000 and crash_stg_2312 == 120000, (crash_fact_2312, crash_stg_2312)
    assert len(crash_running_steps) >= 1, crash_running_steps
    assert crash_wm['active_run_id'] is not None and crash_wm['lset'] == wm_before['lset'], crash_wm

    log('  -> Crash state verified (120,000 committed Fact rows + 120,000 Staging rows + stuck RUNNING audit). Resuming from FACT_LOADED via run_master_pipeline.py...')
    rec_proc = docker_exec_mage([
        'python', '-u', '/home/src/scripts/run_master_pipeline.py',
        'yellow_tripdata_2023-12.parquet',
        '--data-dir', f'{FIXTURE_CONTAINER_DIR}/batch_b',
        '--batch-size', '25000',
    ])
    log_path = save_log(
        'e5_docker_kill_post_fact.log',
        '=== CRASHED WORKER STDOUT ===\n' + worker_out + '\n=== RECOVERY RUN_MASTER_PIPELINE (RESUME FACT_LOADED) ===\n' + rec_proc.stdout + '\n' + rec_proc.stderr,
    )

    after_manifest = psql_json("""
        SELECT file_name, load_status, current_batch_id, staged_rows, fact_rows
        FROM meta.file_manifest WHERE file_name = 'yellow_tripdata_2023-12.parquet'
    """)[0]
    still_running = int(psql_scalar("""
        SELECT COUNT(*) FROM meta.pipeline_step_run
        WHERE pipeline_name = 'master_etl_pipeline' AND status = 'RUNNING'
    """))
    fact_batches_2312 = psql_json("""
        SELECT b.batch_id AS "LoadBatchID", COUNT(*) AS rows, COUNT(DISTINCT f."TripKey") AS distinct_trips
        FROM dds."FactTaxiTrip" f
        JOIN meta.file_manifest m ON m.file_id = f."SourceFileID"
        JOIN meta.batch_log b ON b.batch_key = f."LoadBatchKey"
        WHERE m.file_name = 'yellow_tripdata_2023-12.parquet'
        GROUP BY 1
    """)
    rec_step = psql_json("""
        SELECT run_id, status, rows_out, details
        FROM meta.pipeline_step_run
        WHERE pipeline_name = 'master_etl_pipeline' AND block_uuid = 'recover_stale_batches'
        ORDER BY step_run_id DESC LIMIT 1
    """)[0]
    wm_after = get_watermark('master_etl_pipeline')
    resumed_run_steps = psql_json(f"""
        SELECT block_uuid, status, details->>'skip_reason' AS skip_reason, duration_seconds
        FROM meta.v_pipeline_monitor
        WHERE pipeline_name = 'master_etl_pipeline'
          AND run_id = '{wm_after['last_success_run_id']}'
        ORDER BY step_run_id
    """)
    step_status_map = {s['block_uuid']: s['status'] for s in resumed_run_steps}
    orphans = count_orphan_fks()

    # Verify Stage-Level Resume from FACT_LOADED: original Fact batch preserved, 4 heavy blocks SKIPPED, Hard Gate + Publish ran!
    assert after_manifest['load_status'] == 'PUBLISHED', after_manifest
    assert after_manifest['current_batch_id'] == crashed_batch_id, (
        f'Expected FACT_LOADED resume to preserve crashed_batch_id={crashed_batch_id}, got {after_manifest}'
    )
    assert still_running == 0, still_running
    assert len(fact_batches_2312) == 1, f'Expected single preserved Fact batch: {fact_batches_2312}'
    assert fact_batches_2312[0]['LoadBatchID'] == crashed_batch_id, (
        f'Expected Fact rows NOT to be wiped/reloaded (same LoadBatchID={crashed_batch_id}), got {fact_batches_2312}'
    )
    assert fact_batches_2312[0]['rows'] == fact_batches_2312[0]['distinct_trips'] == 120000, fact_batches_2312
    assert any(
        r['file_name'] == 'yellow_tripdata_2023-12.parquet' and r['action'] == 'RESUME_FROM_FACT_LOADED'
        for r in rec_step['details'].get('resumed_checkpoints', [])
    ), rec_step
    assert int(rec_step['details']['closed_running_steps']) >= 1, rec_step
    for skipped_blk in ('export_parquet_chunks', 'dbt_staging_and_dims', 'load_quarantine', 'dbt_fact_incremental'):
        assert step_status_map.get(skipped_blk) == 'SKIPPED', (
            f'Expected {skipped_blk} SKIPPED on FACT_LOADED resume, got {resumed_run_steps}'
        )
    assert step_status_map.get('quality_audit_and_tests') == 'SUCCESS', resumed_run_steps
    assert step_status_map.get('dbt_build_bi_marts') == 'SUCCESS', resumed_run_steps
    assert step_status_map.get('record_benchmark_metrics') == 'SUCCESS', resumed_run_steps
    assert orphans == 0, orphans
    assert wm_after['lset'] > wm_before['lset'] and wm_after['active_run_id'] is None, wm_after

    dur = round(time.time() - t0, 2)
    EVIDENCE['scenarios']['E5_docker_kill_post_fact'] = {
        'status': 'PASS',
        'duration_seconds': dur,
        'log_file': log_path,
        'kill_exit_code': int(insp['ExitCode']),
        'crash_state': {
            'manifest': crash_manifest,
            'committed_fact_rows_2023_12': crash_fact_2312,
            'committed_staging_rows_2023_12': crash_stg_2312,
            'stuck_running_steps': crash_running_steps,
        },
        'recovery_state': {
            'recover_step': rec_step,
            'resumed_run_steps': resumed_run_steps,
            'manifest_after': after_manifest,
            'fact_batches_after': fact_batches_2312,
            'preserved_original_batch_id': fact_batches_2312[0]['LoadBatchID'] == crashed_batch_id,
            'orphaned_fks': orphans,
            'watermark_after': wm_after,
        },
    }
    log(f'[E5 PASS] Post-Fact docker kill (exit=137) RESUMED straight at Hard Gate (4 heavy blocks SKIPPED, 120,000 Fact rows & LoadBatchID preserved -> PUBLISHED) in {dur}s.')


# =============================================================================
# E6: Quarantine Bad Rows & Strict Hard Gate Fail-Safe + Clean Recovery
# =============================================================================
def scenario_e6_quarantine_and_hard_gate_fail() -> None:
    log('\n=== [E6] QUARANTINE BAD DATA & STRICT HARD GATE FAIL-SAFE ===')
    t0 = time.time()
    wm_before = get_watermark('master_etl_pipeline')
    fact_published_before = int(psql_scalar("""
        SELECT COUNT(*) FROM dds."FactTaxiTrip" f
        JOIN meta.file_manifest m ON m.file_id = f."SourceFileID"
        WHERE m.file_name IN (
            'yellow_tripdata_2021-01.parquet',
            'yellow_tripdata_2024-01.parquet',
            'yellow_tripdata_2023-12.parquet'
        )
    """))
    assert fact_published_before == 124000, fact_published_before

    # Run stages 1-4 on batch_c (2023-11: 1,000 valid + 2 bad passenger_count),
    # then delete 1 Fact row to force reconciliation drift and invoke Hard Gate.
    fail_probe_py = f"""
import sys
sys.path.insert(0, '/home/src')
from lab_project.utils.step_tracker import get_pg_conn
from lab_project.data_loaders.scan_parquet_manifest import scan_and_register_manifest
from lab_project.data_exporters.export_parquet_chunks import export_parquet_batches_to_staging
from lab_project.transformers.dbt_staging_and_dims import dbt_staging_and_dims
from lab_project.transformers.load_quarantine import load_quarantine
from lab_project.transformers.dbt_fact_incremental import dbt_fact_incremental
from lab_project.transformers.quality_audit_and_tests import quality_audit_and_tests

run_id = 'up05_hard_gate_fail_probe'
fname = 'yellow_tripdata_2023-11.parquet'

df_m = scan_and_register_manifest(
    data_dir='{FIXTURE_CONTAINER_DIR}/batch_c',
    file_pattern=fname,
    run_id=run_id,
)
exp = export_parquet_batches_to_staging(df_m, batch_size=500, run_id=run_id)
stg = dbt_staging_and_dims(exp, run_id=run_id)
quar = load_quarantine(stg, run_id=run_id)
assert quar['quarantine_rows'] == 2, f'Expected 2 quarantine rows, got {{quar}}'
fact = dbt_fact_incremental(quar, target_file=fname, run_id=run_id)
assert fact['fact_rows_by_file'][fname] == 1000, fact

# Inject 1-row Fact drift to trigger Hard Gate failure
conn = get_pg_conn()
with conn.cursor() as cur:
    cur.execute(
        'DELETE FROM dds."FactTaxiTrip" WHERE "TripKey" = ('
        '  SELECT f."TripKey" FROM dds."FactTaxiTrip" f'
        '  JOIN meta.file_manifest m ON m.file_id = f."SourceFileID"'
        '  WHERE m.file_name = %s LIMIT 1'
        ')',
        (fname,),
    )
conn.commit()
conn.close()

try:
    quality_audit_and_tests(fact, target_file=fname, run_id=run_id)
    print('UNEXPECTED_PASS')
    sys.exit(2)
except RuntimeError as exc:
    msg = str(exc)
    assert msg.startswith('HARD_GATE_FAILED:'), f'Unexpected error prefix: {{msg}}'
    print('CAUGHT_HARD_GATE_ERROR=' + msg)
"""
    fail_proc = docker_exec_mage(['python', '-u', '-c', fail_probe_py])
    assert 'CAUGHT_HARD_GATE_ERROR=HARD_GATE_FAILED:' in fail_proc.stdout, fail_proc.stdout

    # Verify DB state right after Hard Gate failure
    fail_manifest = psql_json("""
        SELECT file_name, load_status, staged_rows, fact_rows, quarantine_rows, error_message
        FROM meta.file_manifest WHERE file_name = 'yellow_tripdata_2023-11.parquet'
    """)[0]
    fail_wm = get_watermark('master_etl_pipeline')
    fail_step = psql_json("""
        SELECT run_id, block_uuid, status, error_message
        FROM meta.pipeline_step_run
        WHERE pipeline_name = 'master_etl_pipeline'
          AND run_id = 'up05_hard_gate_fail_probe'
          AND block_uuid = 'quality_audit_and_tests'
    """)[0]
    fact_published_during_fail = int(psql_scalar("""
        SELECT COUNT(*) FROM dds."FactTaxiTrip" f
        JOIN meta.file_manifest m ON m.file_id = f."SourceFileID"
        WHERE m.file_name IN (
            'yellow_tripdata_2021-01.parquet',
            'yellow_tripdata_2024-01.parquet',
            'yellow_tripdata_2023-12.parquet'
        )
    """))

    assert fail_manifest['load_status'] == 'FAILED', fail_manifest
    assert 'HARD_GATE_FAILED:' in (fail_manifest['error_message'] or ''), fail_manifest
    assert fail_wm['active_run_id'] is None and fail_wm['cet'] is None, f'Lock not released on Hard Gate fail: {fail_wm}'
    assert fail_wm['lset'] == wm_before['lset'], f'LSET advanced despite Hard Gate fail! {wm_before} -> {fail_wm}'
    assert fail_step['status'] == 'FAILED' and 'HARD_GATE_FAILED:' in fail_step['error_message'], fail_step
    assert fact_published_during_fail == 124000, fact_published_during_fail

    # Clean recovery via real mage run on batch_c
    runtime_vars = json.dumps({
        'data_dir': f'{FIXTURE_CONTAINER_DIR}/batch_c',
        'file_pattern': 'yellow_tripdata_2023-11.parquet',
        'batch_size': 500,
    })
    rec_proc = docker_exec_mage([
        'mage', 'run', 'lab_project', 'master_etl_pipeline',
        '--runtime-vars', runtime_vars,
    ])
    log_path = save_log(
        'e6_hard_gate_fail_and_recovery.log',
        '=== HARD GATE FAIL PROBE ===\n' + fail_proc.stdout + '\n=== CLEAN RECOVERY MAGE RUN ===\n' + rec_proc.stdout + '\n' + rec_proc.stderr,
    )

    rec_manifest = psql_json("""
        SELECT file_name, load_status, staged_rows, fact_rows, quarantine_rows
        FROM meta.file_manifest WHERE file_name = 'yellow_tripdata_2023-11.parquet'
    """)[0]
    quar_2311 = int(psql_scalar("""
        SELECT COUNT(*) FROM staging.quarantine WHERE source_file_name = 'yellow_tripdata_2023-11.parquet'
    """))
    total_fact = int(psql_scalar('SELECT COUNT(*) FROM dds."FactTaxiTrip"'))
    total_quar = int(psql_scalar('SELECT COUNT(*) FROM staging.quarantine'))
    wm_after = get_watermark('master_etl_pipeline')
    orphans = count_orphan_fks()

    assert rec_manifest['load_status'] == 'COMPLETED_WITH_QUARANTINE', rec_manifest
    assert rec_manifest['fact_rows'] == 1000 and rec_manifest['quarantine_rows'] == 2, rec_manifest
    assert quar_2311 == 2, f'Quarantine duplicated on recovery: {quar_2311}'
    assert total_fact == 125000 and total_quar == 5, (total_fact, total_quar)
    assert orphans == 0, orphans
    assert wm_after['lset'] > wm_before['lset'] and wm_after['active_run_id'] is None, wm_after

    dur = round(time.time() - t0, 2)
    EVIDENCE['scenarios']['E6_quarantine_and_hard_gate_fail'] = {
        'status': 'PASS',
        'duration_seconds': dur,
        'log_file': log_path,
        'hard_gate_failure': {
            'manifest': fail_manifest,
            'step': fail_step,
            'lset_unchanged': fail_wm['lset'] == wm_before['lset'],
            'watermark_released': fail_wm['active_run_id'] is None,
            'existing_fact_protected': fact_published_during_fail == 124000,
        },
        'recovery_after_fail': {
            'manifest': rec_manifest,
            'quarantine_2023_11': quar_2311,
            'total_fact_rows': total_fact,
            'total_quarantine_rows': total_quar,
            'orphaned_fks': orphans,
            'watermark': wm_after,
        },
    }
    log(f'[E6 PASS] Hard Gate blocked drift (FAILED, LSET unchanged, lock released), then cleanly recovered to COMPLETED_WITH_QUARANTINE (Total Fact=125,000, Quarantine=5) in {dur}s.')


# =============================================================================
# E8: Stage-Level Checkpoint Resume Matrix (STAGED docker kill + AUDITED + Self-Healing Fallbacks)
# =============================================================================
def scenario_e8_stage_checkpoint_resume_matrix() -> None:
    log('\n=== [E8] STAGE-LEVEL CHECKPOINT RESUME MATRIX (STAGED KILL + AUDITED + FALLBACKS) ===')
    t0 = time.time()
    all_logs: list[str] = []

    # -------------------------------------------------------------------------
    # E8a: Real Power Outage #3 (docker kill right after STAGED / mid-Transform-Fact)
    #      -> Recover via REAL `mage run`: skip export_parquet_chunks & load directly from Staging!
    # -------------------------------------------------------------------------
    log('  [E8a] Real docker kill #3 at STAGED checkpoint (40,000 rows 2022-01) -> resume via `mage run`...')
    wm_before_8a = get_watermark('master_etl_pipeline')
    cname = 'up05-worker-kill-staged'
    proc = spawn_disposable_worker(cname, [
        'python', '-u', '/home/src/scripts/run_master_pipeline.py',
        'yellow_tripdata_2022-01.parquet',
        '--data-dir', f'{FIXTURE_CONTAINER_DIR}/batch_d',
        '--batch-size', '10000',
    ])

    caught = False
    deadline = time.time() + 180
    while time.time() < deadline:
        rows = psql_json("""
            SELECT m.load_status, m.current_batch_id, m.staged_rows,
                   (SELECT COUNT(*) FROM meta.pipeline_step_run s
                    WHERE s.pipeline_name = 'master_etl_pipeline'
                      AND s.block_uuid IN ('dbt_staging_and_dims', 'load_quarantine', 'dbt_fact_incremental')
                      AND s.status = 'RUNNING') AS running_post_staging
            FROM meta.file_manifest m
            WHERE m.file_name = 'yellow_tripdata_2022-01.parquet'
        """)
        if rows and rows[0]['load_status'] == 'STAGED' and int(rows[0]['running_post_staging']) >= 1:
            log(f'  -> Detected STAGED + active downstream block ({rows[0]}) -> executing REAL `docker kill {cname}`!')
            run_cmd(['docker', 'kill', cname])
            caught = True
            break
        if proc.poll() is not None:
            break
        time.sleep(0.2)

    worker_out, _ = proc.communicate(timeout=30)
    assert caught, f'Failed to catch STAGED + running downstream state! Worker output:\n{worker_out[-2500:]}'
    insp = json.loads(run_cmd(['docker', 'inspect', cname, '--format', '{{json .State}}']).stdout)
    run_cmd(['docker', 'rm', '-f', cname], check=False)
    assert insp['Running'] is False and int(insp['ExitCode']) == 137, insp

    crash_mf_8a = psql_json("""
        SELECT file_name, load_status, current_batch_id, staged_rows, fact_rows
        FROM meta.file_manifest WHERE file_name = 'yellow_tripdata_2022-01.parquet'
    """)[0]
    crashed_batch_8a = crash_mf_8a['current_batch_id']
    crash_stg_8a = int(psql_scalar("""
        SELECT COUNT(*) FROM staging.raw_yellow_trips WHERE source_file_name = 'yellow_tripdata_2022-01.parquet'
    """))
    assert crash_mf_8a['load_status'] == 'STAGED' and crash_stg_8a == 40000, (crash_mf_8a, crash_stg_8a)

    # Recover via real `mage run`
    rv_d = json.dumps({
        'data_dir': f'{FIXTURE_CONTAINER_DIR}/batch_d',
        'file_pattern': 'yellow_tripdata_2022-01.parquet',
        'batch_size': 10000,
    })
    rec_8a = docker_exec_mage(['mage', 'run', 'lab_project', 'master_etl_pipeline', '--runtime-vars', rv_d])
    all_logs.append('=== E8a CRASHED WORKER ===\n' + worker_out + '\n=== E8a MAGE RESUME FROM STAGED ===\n' + rec_8a.stdout + '\n' + rec_8a.stderr)

    wm_after_8a = get_watermark('master_etl_pipeline')
    steps_8a = psql_json(f"""
        SELECT block_uuid, status, details->>'skip_reason' AS skip_reason, duration_seconds
        FROM meta.v_pipeline_monitor
        WHERE pipeline_name = 'master_etl_pipeline'
          AND run_id = '{wm_after_8a['last_success_run_id']}'
        ORDER BY step_run_id
    """)
    map_8a = {s['block_uuid']: s for s in steps_8a}
    rec_step_8a = psql_json("""
        SELECT details FROM meta.pipeline_step_run
        WHERE pipeline_name = 'master_etl_pipeline' AND block_uuid = 'recover_stale_batches'
        ORDER BY step_run_id DESC LIMIT 1
    """)[0]['details']
    fact_8a = psql_json("""
        SELECT b.batch_id AS "LoadBatchID", COUNT(*) AS rows, COUNT(DISTINCT f."TripKey") AS distinct_trips
        FROM dds."FactTaxiTrip" f
        JOIN meta.file_manifest m ON m.file_id = f."SourceFileID"
        JOIN meta.batch_log b ON b.batch_key = f."LoadBatchKey"
        WHERE m.file_name = 'yellow_tripdata_2022-01.parquet'
        GROUP BY 1
    """)
    mf_after_8a = psql_json("""
        SELECT load_status, current_batch_id, staged_rows, fact_rows
        FROM meta.file_manifest WHERE file_name = 'yellow_tripdata_2022-01.parquet'
    """)[0]

    assert mf_after_8a['load_status'] == 'PUBLISHED' and mf_after_8a['fact_rows'] == 40000, mf_after_8a
    assert any(
        r['file_name'] == 'yellow_tripdata_2022-01.parquet' and r['action'] == 'RESUME_FROM_STAGED'
        for r in rec_step_8a.get('resumed_checkpoints', [])
    ), rec_step_8a
    assert map_8a['export_parquet_chunks']['status'] == 'SKIPPED', steps_8a
    assert map_8a['export_parquet_chunks']['skip_reason'] == 'RESUMED_FROM_STAGED', steps_8a
    for blk in ('dbt_staging_and_dims', 'load_quarantine', 'dbt_fact_incremental', 'quality_audit_and_tests', 'dbt_build_bi_marts', 'record_benchmark_metrics'):
        assert map_8a[blk]['status'] == 'SUCCESS', (blk, steps_8a)
    assert len(fact_8a) == 1 and fact_8a[0]['LoadBatchID'] == crashed_batch_8a, (
        f'Expected Fact built directly from pre-crash Staging batch {crashed_batch_8a}, got {fact_8a}'
    )
    assert fact_8a[0]['rows'] == fact_8a[0]['distinct_trips'] == 40000, fact_8a
    assert wm_after_8a['lset'] > wm_before_8a['lset'] and wm_after_8a['active_run_id'] is None, wm_after_8a
    log('  [E8a PASS] STAGED docker kill (exit=137) resumed via `mage run`: export_parquet_chunks SKIPPED, 40,000 rows built directly from pre-crash Staging -> PUBLISHED!')

    # -------------------------------------------------------------------------
    # E8b: Crash right after Hard Gate (AUDITED) -> Resume straight at Publish only (5 blocks SKIPPED!)
    # -------------------------------------------------------------------------
    log('  [E8b] Simulating crash at AUDITED (500 rows 2022-02) -> resume straight at Publish via `mage run`...')
    wm_before_8b = get_watermark('master_etl_pipeline')
    stage_to_audited_py = f"""
import sys
sys.path.insert(0, '/home/src')
from lab_project.data_loaders.scan_parquet_manifest import scan_and_register_manifest
from lab_project.data_exporters.export_parquet_chunks import export_parquet_batches_to_staging
from lab_project.transformers.dbt_staging_and_dims import dbt_staging_and_dims
from lab_project.transformers.load_quarantine import load_quarantine
from lab_project.transformers.dbt_fact_incremental import dbt_fact_incremental
from lab_project.transformers.quality_audit_and_tests import quality_audit_and_tests

run_id = 'up05_audited_crash_probe'
fname = 'yellow_tripdata_2022-02.parquet'
df_m = scan_and_register_manifest(data_dir='{FIXTURE_CONTAINER_DIR}/batch_e', file_pattern=fname, run_id=run_id)
exp = export_parquet_batches_to_staging(df_m, batch_size=500, run_id=run_id)
stg = dbt_staging_and_dims(exp, run_id=run_id)
quar = load_quarantine(stg, run_id=run_id)
fact = dbt_fact_incremental(quar, target_file=fname, run_id=run_id)
audit = quality_audit_and_tests(fact, target_file=fname, run_id=run_id)
print('STOPPED_AT_AUDITED:', audit['fact_rows'])
"""
    probe_8b = docker_exec_mage(['python', '-u', '-c', stage_to_audited_py])
    assert 'STOPPED_AT_AUDITED: 500' in probe_8b.stdout, probe_8b.stdout
    mf_pre_8b = psql_json("SELECT load_status, fact_rows FROM meta.file_manifest WHERE file_name = 'yellow_tripdata_2022-02.parquet'")[0]
    assert mf_pre_8b['load_status'] == 'AUDITED' and mf_pre_8b['fact_rows'] == 500, mf_pre_8b

    rv_e = json.dumps({
        'data_dir': f'{FIXTURE_CONTAINER_DIR}/batch_e',
        'file_pattern': 'yellow_tripdata_2022-02.parquet',
        'batch_size': 500,
    })
    rec_8b = docker_exec_mage(['mage', 'run', 'lab_project', 'master_etl_pipeline', '--runtime-vars', rv_e])
    all_logs.append('=== E8b MAGE RESUME FROM AUDITED ===\n' + rec_8b.stdout + '\n' + rec_8b.stderr)

    wm_after_8b = get_watermark('master_etl_pipeline')
    steps_8b = psql_json(f"""
        SELECT block_uuid, status, details->>'skip_reason' AS skip_reason, duration_seconds
        FROM meta.v_pipeline_monitor
        WHERE pipeline_name = 'master_etl_pipeline'
          AND run_id = '{wm_after_8b['last_success_run_id']}'
        ORDER BY step_run_id
    """)
    map_8b = {s['block_uuid']: s for s in steps_8b}
    for blk in ('export_parquet_chunks', 'dbt_staging_and_dims', 'load_quarantine', 'dbt_fact_incremental', 'quality_audit_and_tests'):
        assert map_8b[blk]['status'] == 'SKIPPED', (blk, steps_8b)
    assert map_8b['dbt_build_bi_marts']['status'] == 'SUCCESS', steps_8b
    assert map_8b['record_benchmark_metrics']['status'] == 'SUCCESS', steps_8b
    mf_post_8b = psql_json("SELECT load_status, fact_rows FROM meta.file_manifest WHERE file_name = 'yellow_tripdata_2022-02.parquet'")[0]
    assert mf_post_8b['load_status'] == 'PUBLISHED' and mf_post_8b['fact_rows'] == 500, mf_post_8b
    assert wm_after_8b['lset'] > wm_before_8b['lset'] and wm_after_8b['active_run_id'] is None, wm_after_8b
    log('  [E8b PASS] AUDITED checkpoint resumed via `mage run`: ALL 5 heavy blocks SKIPPED, dbt_build_bi_marts + record_benchmark_metrics executed -> PUBLISHED!')

    # -------------------------------------------------------------------------
    # E8c-1: Corrupt FACT_LOADED while Staging intact -> Auto-Downgrade FACT_LOADED -> STAGED (still skips Parquet reload!)
    # -------------------------------------------------------------------------
    log('  [E8c-1] Corrupt FACT_LOADED (1 missing Fact row) with intact Staging -> auto-downgrade to STAGED...')
    psql_exec("""
        UPDATE meta.file_manifest
        SET load_status = 'FACT_LOADED'
        WHERE file_name = 'yellow_tripdata_2022-02.parquet';
        DELETE FROM dds."FactTaxiTrip"
        WHERE "TripKey" = (
            SELECT f."TripKey" FROM dds."FactTaxiTrip" f
            JOIN meta.file_manifest m ON m.file_id = f."SourceFileID"
            WHERE m.file_name = 'yellow_tripdata_2022-02.parquet'
            LIMIT 1
        );
    """)
    rec_8c1 = docker_exec_mage(['mage', 'run', 'lab_project', 'master_etl_pipeline', '--runtime-vars', rv_e])
    all_logs.append('=== E8c-1 DOWNGRADE FACT_LOADED -> STAGED ===\n' + rec_8c1.stdout + '\n' + rec_8c1.stderr)

    wm_8c1 = get_watermark('master_etl_pipeline')
    steps_8c1 = psql_json(f"""
        SELECT block_uuid, status, details->>'skip_reason' AS skip_reason
        FROM meta.v_pipeline_monitor
        WHERE pipeline_name = 'master_etl_pipeline'
          AND run_id = '{wm_8c1['last_success_run_id']}'
        ORDER BY step_run_id
    """)
    map_8c1 = {s['block_uuid']: s for s in steps_8c1}
    rec_step_8c1 = psql_json("""
        SELECT details FROM meta.pipeline_step_run
        WHERE pipeline_name = 'master_etl_pipeline' AND block_uuid = 'recover_stale_batches'
        ORDER BY step_run_id DESC LIMIT 1
    """)[0]['details']
    fact_cnt_8c1 = int(psql_scalar("SELECT COUNT(*) FROM dds.\"FactTaxiTrip\" f JOIN meta.file_manifest m ON m.file_id = f.\"SourceFileID\" WHERE m.file_name = 'yellow_tripdata_2022-02.parquet'"))
    assert any(
        r['file_name'] == 'yellow_tripdata_2022-02.parquet' and r['action'] == 'DOWNGRADE_TO_STAGED'
        for r in rec_step_8c1.get('resumed_checkpoints', [])
    ), rec_step_8c1
    assert map_8c1['export_parquet_chunks']['status'] == 'SKIPPED', steps_8c1
    assert map_8c1['dbt_fact_incremental']['status'] == 'SUCCESS', steps_8c1
    assert fact_cnt_8c1 == 500, fact_cnt_8c1
    log('  [E8c-1 PASS] Corrupt FACT_LOADED auto-downgraded to STAGED: Parquet reload STILL SKIPPED, Fact rebuilt cleanly to 500 rows!')

    # -------------------------------------------------------------------------
    # E8c-2: Corrupt/Wiped STAGED -> Auto-Fallback Rollback to PENDING (reloads from Parquet cleanly!)
    # -------------------------------------------------------------------------
    log('  [E8c-2] Wiped STAGED rows (simulating lost staging) -> auto-fallback rollback to PENDING & reload...')
    psql_exec("""
        DELETE FROM staging.raw_yellow_trips WHERE source_file_name = 'yellow_tripdata_2022-02.parquet';
        DELETE FROM dds."FactTaxiTrip"
        WHERE "SourceFileID" IN (
            SELECT file_id FROM meta.file_manifest WHERE file_name = 'yellow_tripdata_2022-02.parquet'
        );
        UPDATE meta.file_manifest
        SET load_status = 'STAGED', staged_rows = 500, fact_rows = 0
        WHERE file_name = 'yellow_tripdata_2022-02.parquet';
    """)
    rec_8c2 = docker_exec_mage(['mage', 'run', 'lab_project', 'master_etl_pipeline', '--runtime-vars', rv_e])
    all_logs.append('=== E8c-2 FALLBACK WIPED STAGED -> PENDING ===\n' + rec_8c2.stdout + '\n' + rec_8c2.stderr)

    wm_8c2 = get_watermark('master_etl_pipeline')
    steps_8c2 = psql_json(f"""
        SELECT block_uuid, status, details->>'skip_reason' AS skip_reason
        FROM meta.v_pipeline_monitor
        WHERE pipeline_name = 'master_etl_pipeline'
          AND run_id = '{wm_8c2['last_success_run_id']}'
        ORDER BY step_run_id
    """)
    map_8c2 = {s['block_uuid']: s for s in steps_8c2}
    rec_step_8c2 = psql_json("""
        SELECT details FROM meta.pipeline_step_run
        WHERE pipeline_name = 'master_etl_pipeline' AND block_uuid = 'recover_stale_batches'
        ORDER BY step_run_id DESC LIMIT 1
    """)[0]['details']
    fact_cnt_8c2 = int(psql_scalar("SELECT COUNT(*) FROM dds.\"FactTaxiTrip\" f JOIN meta.file_manifest m ON m.file_id = f.\"SourceFileID\" WHERE m.file_name = 'yellow_tripdata_2022-02.parquet'"))
    orphans = count_orphan_fks()
    assert any(
        r['file_name'] == 'yellow_tripdata_2022-02.parquet' and r['action'] == 'ROLLBACK_TO_PENDING'
        for r in rec_step_8c2.get('recovered_files', [])
    ), rec_step_8c2
    assert map_8c2['export_parquet_chunks']['status'] == 'SUCCESS', steps_8c2
    assert fact_cnt_8c2 == 500 and orphans == 0, (fact_cnt_8c2, orphans)
    log('  [E8c-2 PASS] Wiped STAGED safely fell back to PENDING, reloaded 500 rows from Parquet -> PUBLISHED (0 Orphans)!')

    log_path = save_log('e8_stage_checkpoint_resume_matrix.log', '\n\n'.join(all_logs))
    dur = round(time.time() - t0, 2)
    EVIDENCE['scenarios']['E8_stage_checkpoint_resume_matrix'] = {
        'status': 'PASS',
        'duration_seconds': dur,
        'log_file': log_path,
        'E8a_staged_docker_kill_resume': {
            'kill_exit_code': int(insp['ExitCode']),
            'preserved_batch_id': crashed_batch_8a,
            'steps': steps_8a,
            'fact_batches': fact_8a,
        },
        'E8b_audited_resume': {
            'steps': steps_8b,
            'manifest_after': mf_post_8b,
        },
        'E8c_self_healing_fallbacks': {
            'downgrade_fact_to_staged': {'steps': steps_8c1, 'fact_rows': fact_cnt_8c1},
            'fallback_wiped_staged_to_pending': {'steps': steps_8c2, 'fact_rows': fact_cnt_8c2},
        },
        'orphaned_fks': orphans,
    }
    log(f'[E8 PASS] Complete Stage-Level Checkpoint Resume Matrix (STAGED kill + AUDITED + Downgrade + Fallback) PASS in {dur}s.')


# =============================================================================
# E7: DB Monitor Views & Full Load 7-Block Regression (UP03 B1-B4)
# =============================================================================
def scenario_e7_monitor_views_and_full_load_regression(skip_up03: bool = False) -> None:
    log('\n=== [E7] DB MONITOR VIEWS & FULL LOAD 7-BLOCK REGRESSION (UP03) ===')
    t0 = time.time()

    run_summaries = psql_json("""
        SELECT pipeline_name, run_id, run_status, block_steps, file_steps, success_steps,
               failed_steps, skipped_steps, running_steps, total_attempts, total_rows_out,
               total_quarantine_rows, total_duration_seconds
        FROM meta.v_pipeline_run_summary
        WHERE pipeline_name = 'master_etl_pipeline'
        ORDER BY started_at
    """)
    stuck_running = sum(int(r['running_steps']) for r in run_summaries)
    assert stuck_running == 0, f'Found stuck RUNNING steps in monitor view: {run_summaries}'
    statuses_seen = {r['run_status'] for r in run_summaries}
    assert 'SUCCESS' in statuses_seen and 'FAILED' in statuses_seen, (
        f'Expected both SUCCESS and FAILED runs in monitor summary: {run_summaries}'
    )

    monitor_sample = psql_json("""
        SELECT run_id, block_uuid, status, rows_in, rows_out, quarantine_rows,
               duration_seconds, LEFT(COALESCE(error_message, ''), 120) AS error_preview
        FROM meta.v_pipeline_monitor
        WHERE pipeline_name = 'master_etl_pipeline'
        ORDER BY step_run_id DESC
        LIMIT 20
    """)

    up03_result: dict[str, Any] = {'skipped': skip_up03}
    if not skip_up03:
        log('  -> Running UP03 Full Load 7-block suite (scripts/test_up03.py inside lab-mage)...')
        up03_t0 = time.time()
        up03_proc = run_cmd(
            ['docker', 'exec', MAGE_CONTAINER, 'python', '-u', '/home/src/scripts/test_up03.py'],
            timeout=900,
        )
        up03_dur = round(time.time() - up03_t0, 2)
        up03_log = save_log('e7_up03_full_load_regression.log', up03_proc.stdout + '\n' + up03_proc.stderr)
        assert 'ALL UP03 TESTS (B1..B4) PASSED 100%!' in up03_proc.stdout, up03_proc.stdout[-1500:]
        up03_result = {
            'skipped': False,
            'status': 'PASS',
            'duration_seconds': up03_dur,
            'log_file': up03_log,
        }

    dur = round(time.time() - t0, 2)
    EVIDENCE['scenarios']['E7_monitor_views_and_full_load'] = {
        'status': 'PASS',
        'duration_seconds': dur,
        'master_run_summaries': run_summaries,
        'monitor_recent_20': monitor_sample,
        'stuck_running_steps': stuck_running,
        'up03_full_load_regression': up03_result,
    }
    log(f'[E7 PASS] DB Monitor Views verified ({len(run_summaries)} runs, 0 stuck RUNNING) & UP03 7-block Full Load PASS in {dur}s.')


def cleanup(*, keep_db: bool = False) -> None:
    log('Cleaning up disposable containers, fixtures, and test database...')
    for cname in set(WORKER_CONTAINERS):
        run_cmd(['docker', 'rm', '-f', cname], check=False)
    if FIXTURE_HOST_DIR.exists():
        shutil.rmtree(FIXTURE_HOST_DIR, ignore_errors=True)
    if not keep_db:
        psql_exec(
            f"""
            SELECT pg_terminate_backend(pid)
            FROM pg_stat_activity
            WHERE datname = '{TEST_DB}' AND pid <> pg_backend_pid();
            DROP DATABASE IF EXISTS {TEST_DB};
            """,
            dbname='postgres',
            check=False,
        )
        log(f'[CLEANUP OK] Dropped disposable DB {TEST_DB} and removed temporary fixtures.')
    else:
        log(f'[CLEANUP] Kept {TEST_DB} (--keep-db) and removed temporary fixtures.')


def main() -> int:
    parser = argparse.ArgumentParser(description='UP05 End-to-End Integration & Fault-Injection Test Suite')
    parser.add_argument('--keep-db', action='store_true', help='Keep dw_up05_e2e_test after run for manual inspection')
    parser.add_argument('--skip-up03', action='store_true', help='Skip running scripts/test_up03.py inside E7')
    args = parser.parse_args()

    t_all = time.time()
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)

    try:
        bootstrap_test_db()
        build_fixtures()
        scenario_e1_multifile_mage_run()
        scenario_e2_idempotent_rerun()
        scenario_e3_dynamic_dq_and_kpi()
        scenario_e4_docker_kill_mid_staging()
        scenario_e5_docker_kill_post_fact()
        scenario_e6_quarantine_and_hard_gate_fail()
        scenario_e8_stage_checkpoint_resume_matrix()
        scenario_e7_monitor_views_and_full_load_regression(skip_up03=args.skip_up03)

        EVIDENCE['overall_status'] = 'PASS'
        EVIDENCE['finished_at_utc'] = datetime.now(timezone.utc).isoformat()
        EVIDENCE['total_duration_seconds'] = round(time.time() - t_all, 2)
        ev_path = REPORTS_DIR / 'up05_evidence.json'
        ev_path.write_text(json.dumps(EVIDENCE, indent=2, ensure_ascii=False, default=str), encoding='utf-8')

        log('\n' + '=' * 80)
        log(f'ALL 8 UP05 E2E SCENARIOS PASSED (E1..E8) IN {EVIDENCE["total_duration_seconds"]}s!')
        log(f'Evidence saved to: {ev_path}')
        log('=' * 80)
        return 0

    except Exception as exc:
        EVIDENCE['overall_status'] = 'FAIL'
        EVIDENCE['error'] = str(exc)
        EVIDENCE['finished_at_utc'] = datetime.now(timezone.utc).isoformat()
        EVIDENCE['total_duration_seconds'] = round(time.time() - t_all, 2)
        ev_path = REPORTS_DIR / 'up05_evidence.json'
        ev_path.write_text(json.dumps(EVIDENCE, indent=2, ensure_ascii=False, default=str), encoding='utf-8')
        log(f'\n[UP05 FAILED] {exc}')
        return 1

    finally:
        cleanup(keep_db=args.keep_db)


if __name__ == '__main__':
    sys.exit(main())
