"""
UP03: Core Safe-LOGGED Bulk Backfill engine shared by initial_backfill_pipeline
Mage blocks and scripts/run_s03_batch_36m.py.

Key properties:
  - Zero hard-coded file counts or row counts (works for 1 file, N files, or 36 months)
  - Safe-LOGGED mode: dds."FactTaxiTrip" stays LOGGED (crash-safe, no 60GB WAL spike),
    only staging.raw_yellow_trips switches to UNLOGGED
  - Dynamic FK drop/restore handling both uppercase and lowercase constraint names
    and validating any previously left NOT VALID constraints on resume
  - Uses UP02 macro refresh_quarantine_for_staged_files when rejects are detected
  - Dynamic Handover Verification Gate over the exact target files in the run
"""
import json
import os
import subprocess
import time
from pathlib import Path

import pandas as pd
from psycopg2.extras import RealDictCursor

from lab_project.data_exporters.export_parquet_chunks import export_parquet_batches_to_staging

PIPELINE_NAME = 'initial_backfill_pipeline'

EXPECTED_FACT_INDEXES = [
    ('idx_fact_pickup_date', '("PickupDateKey")'),
    ('idx_fact_pickup_zone', '("PickupZoneKey")'),
]

# Legacy secondary indexes trimmed when BI reads from the pre-aggregated mart layer
LEGACY_FACT_INDEXES = [
    'idx_fact_dropoff_date',
    'idx_fact_pickup_time',
    'idx_fact_dropoff_time',
    'idx_fact_dropoff_zone',
    'idx_fact_vendor',
    'idx_fact_payment',
    'idx_fact_ratecode',
    'idx_fact_passenger_grp',
    'idx_fact_distance_band',
    'idx_fact_usable_flags',
]

EXPECTED_FACT_FKS = [
    ('FactTaxiTrip_PickupDateKey_fkey', '"PickupDateKey"', 'dds."DimDate"("DateKey")'),
    ('FactTaxiTrip_DropoffDateKey_fkey', '"DropoffDateKey"', 'dds."DimDate"("DateKey")'),
    ('FactTaxiTrip_PickupTimeKey_fkey', '"PickupTimeKey"', 'dds."DimTime"("TimeKey")'),
    ('FactTaxiTrip_DropoffTimeKey_fkey', '"DropoffTimeKey"', 'dds."DimTime"("TimeKey")'),
    ('FactTaxiTrip_PickupZoneKey_fkey', '"PickupZoneKey"', 'dds."DimZone"("ZoneKey")'),
    ('FactTaxiTrip_DropoffZoneKey_fkey', '"DropoffZoneKey"', 'dds."DimZone"("ZoneKey")'),
    ('FactTaxiTrip_VendorKey_fkey', '"VendorKey"', 'dds."DimVendor"("VendorKey")'),
    ('FactTaxiTrip_PaymentTypeKey_fkey', '"PaymentTypeKey"', 'dds."DimPaymentType"("PaymentTypeKey")'),
    ('FactTaxiTrip_RateCodeKey_fkey', '"RateCodeKey"', 'dds."DimRateCode"("RateCodeKey")'),
    ('FactTaxiTrip_PassengerGroupKey_fkey', '"PassengerGroupKey"', 'dds."DimPassengerGroup"("PassengerGroupKey")'),
    ('FactTaxiTrip_DistanceBandKey_fkey', '"DistanceBandKey"', 'dds."DimDistanceBand"("DistanceBandKey")'),
]


def resolve_project_root() -> Path:
    if '__file__' in globals():
        return Path(__file__).resolve().parents[2]
    if Path('/home/src/lab_project').exists():
        return Path('/home/src')
    return Path.cwd()


def resolve_dbt_dir() -> Path:
    return resolve_project_root() / 'dbt_project'


def run_dbt_cmd(cmd: list[str], desc: str = '') -> tuple[float, str]:
    dbt_dir = resolve_dbt_dir()
    t0 = time.time()
    print(f"  [CMD] {desc}: {' '.join(cmd)}", flush=True)
    env = os.environ.copy()
    env['PGOPTIONS'] = (env.get('PGOPTIONS', '') + ' -c jit=off').strip()
    res = subprocess.run(cmd, cwd=dbt_dir, env=env, capture_output=True, text=True, close_fds=True)
    dur = round(time.time() - t0, 2)
    if res.returncode != 0:
        print(f"  [ERROR] {desc} thất bại sau {dur}s:", flush=True)
        print((res.stderr or res.stdout)[-1500:], flush=True)
        raise RuntimeError(f"Command failed ({res.returncode}): {' '.join(cmd)}")
    return dur, (res.stdout or '')[-500:]


def inspect_fact_physical_state(conn) -> dict:
    """Inspect live LOGGED mode, PK, 11 FKs and 3 essential Indexes on dds.FactTaxiTrip."""
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT relpersistence FROM pg_class WHERE oid = 'dds.\"FactTaxiTrip\"'::regclass;")
        relp = cur.fetchone()['relpersistence']

        cur.execute(
            """
            SELECT conname, contype, convalidated
            FROM pg_constraint
            WHERE conrelid = 'dds."FactTaxiTrip"'::regclass
            ORDER BY contype, conname;
            """
        )
        cons = cur.fetchall()

        cur.execute(
            """
            SELECT indexname
            FROM pg_indexes
            WHERE schemaname = 'dds' AND tablename = 'FactTaxiTrip'
            ORDER BY indexname;
            """
        )
        idx_names = [r['indexname'] for r in cur.fetchall()]
    conn.commit()

    pk_cons = [c for c in cons if c['contype'] == 'p']
    uq_cons = [c for c in cons if c['contype'] == 'u']
    fk_cons = [c for c in cons if c['contype'] == 'f']

    pk_exists = any(c['conname'].lower() == 'facttaxitrip_pkey' for c in pk_cons)
    unique_lineage_exists = any(c['conname'].lower() == 'uq_fact_source_lineage' for c in uq_cons)
    fk_count = len(fk_cons)
    fk_all_valid = (fk_count == len(EXPECTED_FACT_FKS)) and all(bool(c['convalidated']) for c in fk_cons)
    has_temp_idx = 'idx_fact_temp_source_file' in idx_names
    legacy_present = [name for name in LEGACY_FACT_INDEXES if name in idx_names]
    expected_idx_total = len(EXPECTED_FACT_INDEXES) + 1  # 2 essential secondary + 1 PK

    is_fully_restored = (
        relp == 'p'
        and pk_exists
        and not unique_lineage_exists
        and fk_all_valid
        and len(idx_names) == expected_idx_total
        and not has_temp_idx
        and not legacy_present
    )

    return {
        'relpersistence': relp,
        'pk_exists': pk_exists,
        'unique_lineage_exists': unique_lineage_exists,
        'fk_count': fk_count,
        'fk_all_valid': fk_all_valid,
        'constraint_count': len(cons),
        'index_count': len(idx_names),
        'legacy_index_count': len(legacy_present),
        'has_temp_source_file_idx': has_temp_idx,
        'is_fully_restored': is_fully_restored,
    }


def prepare_safe_bulk_mode(conn) -> dict:
    """
    Safe-LOGGED Bulk Mode:
      1. Keep dds."FactTaxiTrip" LOGGED (crash-safe, avoids 60GB SET LOGGED WAL spike)
      2. Switch staging.raw_yellow_trips to UNLOGGED
      3. Drop ALL FKs (dynamic query handles both uppercase/lowercase names), PK, UNIQUE, 12 Indexes
      4. Create lightweight temporary index idx_fact_temp_source_file on ("SourceFileID")
    """
    print("\n[SAFE-BULK] Giữ FactTaxiTrip LOGGED & tạm gỡ PK/Unique/Indexes/FKs để nạp nhanh...", flush=True)
    t0 = time.time()
    dropped_fks = []
    dropped_constraints = []
    dropped_indexes = []

    with conn.cursor() as cur:
        # 1. Drop every FK dynamically regardless of identifier casing
        cur.execute(
            """
            SELECT conname
            FROM pg_constraint
            WHERE conrelid = 'dds."FactTaxiTrip"'::regclass AND contype = 'f'
            ORDER BY conname;
            """
        )
        for (conname,) in cur.fetchall():
            cur.execute(f'ALTER TABLE dds."FactTaxiTrip" DROP CONSTRAINT IF EXISTS "{conname}";')
            dropped_fks.append(conname)

        # 2. Drop PK and Unique lineage constraint
        for conname in ('FactTaxiTrip_pkey', 'uq_fact_source_lineage'):
            cur.execute(
                """
                SELECT conname FROM pg_constraint
                WHERE conrelid = 'dds."FactTaxiTrip"'::regclass AND lower(conname) = lower(%s);
                """,
                (conname,),
            )
            found = cur.fetchone()
            if found:
                cur.execute(f'ALTER TABLE dds."FactTaxiTrip" DROP CONSTRAINT IF EXISTS "{found[0]}";')
                dropped_constraints.append(found[0])

        # 3. Drop essential and any legacy secondary B-Tree indexes (count only indexes that actually existed)
        cur.execute(
            """
            SELECT indexname FROM pg_indexes
            WHERE schemaname = 'dds' AND tablename = 'FactTaxiTrip';
            """
        )
        existing_idx_names = {r[0] for r in cur.fetchall()}
        for idx_name, _ in EXPECTED_FACT_INDEXES:
            cur.execute(f'DROP INDEX IF EXISTS dds.{idx_name};')
            if idx_name in existing_idx_names:
                dropped_indexes.append(idx_name)
        for idx_name in LEGACY_FACT_INDEXES:
            cur.execute(f'DROP INDEX IF EXISTS dds.{idx_name};')
            if idx_name in existing_idx_names:
                dropped_indexes.append(idx_name)

        # 4. Keep FactTaxiTrip LOGGED; only staging table becomes UNLOGGED
        cur.execute('ALTER TABLE staging.raw_yellow_trips SET UNLOGGED;')

        # 5. Create lightweight temp index for fast per-file resume / delete
        cur.execute(
            'CREATE INDEX IF NOT EXISTS idx_fact_temp_source_file ON dds."FactTaxiTrip" ("SourceFileID");'
        )
    conn.commit()

    dur = round(time.time() - t0, 2)
    print(
        f"[SAFE-BULK] Đã gỡ {len(dropped_fks)} FKs, {len(dropped_constraints)} PK/Unique, "
        f"{len(dropped_indexes)} Indexes trong {dur}s.",
        flush=True,
    )
    return {
        'dropped_fks': len(dropped_fks),
        'dropped_constraints': dropped_constraints,
        'dropped_indexes': len(dropped_indexes),
        'temp_index_created': 'idx_fact_temp_source_file',
        'duration_seconds': dur,
    }


def restore_fact_indexes_and_fks(conn) -> dict:
    """
    Idempotent step-by-step restore (each step commits independently so resume is safe):
      - Drop temporary SourceFileID index
      - Ensure FactTaxiTrip is LOGGED (relpersistence='p')
      - Drop legacy redundant constraint uq_fact_source_lineage & 10 low-cardinality indexes if present
      - Restore PK, 2 essential secondary B-Tree indexes (PickupDateKey, PickupZoneKey)
      - Restore & VALIDATE all 11 FKs (also validates any pre-existing NOT VALID FK)
      - ANALYZE dds."FactTaxiTrip"
    """
    print("\n[RESTORE] Đang khôi phục PK, 2 Indexes thiết yếu & 11 FKs trên dds.\"FactTaxiTrip\"...", flush=True)
    t0 = time.time()
    step_timings = {}

    def _run_step(label: str, stmt: str):
        st = time.time()
        with conn.cursor() as cur:
            cur.execute("SET maintenance_work_mem = '512MB';")
            cur.execute("SET max_parallel_maintenance_workers = 2;")
            cur.execute(stmt)
        conn.commit()
        dt = round(time.time() - st, 2)
        step_timings[label] = dt
        print(f"  [RESTORE-OK] {label} ({dt}s)", flush=True)

    _run_step('drop_temp_source_file_idx', 'DROP INDEX IF EXISTS dds.idx_fact_temp_source_file;')

    # 1. Ensure LOGGED
    with conn.cursor() as cur:
        cur.execute("SELECT relpersistence FROM pg_class WHERE oid = 'dds.\"FactTaxiTrip\"'::regclass;")
        relp = cur.fetchone()[0]
    conn.commit()
    if relp != 'p':
        _run_step('set_fact_logged', 'ALTER TABLE dds."FactTaxiTrip" SET LOGGED;')
    else:
        print('  [RESTORE-SKIP] dds."FactTaxiTrip" đã ở chế độ LOGGED (relpersistence=\'p\').', flush=True)

    # Read existing constraints (preserve exact casing & validation flag)
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT lower(conname), conname, convalidated
            FROM pg_constraint
            WHERE conrelid = 'dds."FactTaxiTrip"'::regclass;
            """
        )
        existing_cons = {r[0]: (r[1], bool(r[2])) for r in cur.fetchall()}
    conn.commit()

    # 2. Drop legacy redundant unique constraint if still present & restore PK
    if 'uq_fact_source_lineage' in existing_cons:
        _run_step(
            'drop_legacy_uq_source_lineage',
            'ALTER TABLE dds."FactTaxiTrip" DROP CONSTRAINT IF EXISTS uq_fact_source_lineage;',
        )
    if 'facttaxitrip_pkey' not in existing_cons:
        _run_step(
            'add_pk_tripkey',
            'ALTER TABLE dds."FactTaxiTrip" ADD CONSTRAINT "FactTaxiTrip_pkey" PRIMARY KEY ("TripKey");',
        )

    # 3. Drop legacy low-cardinality indexes if still present & restore essential B-Tree indexes
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT indexname FROM pg_indexes
            WHERE schemaname = 'dds' AND tablename = 'FactTaxiTrip';
            """
        )
        present_indexes = {r[0] for r in cur.fetchall()}
    conn.commit()
    for idx_name in LEGACY_FACT_INDEXES:
        if idx_name in present_indexes:
            _run_step(f'drop_legacy_{idx_name}', f'DROP INDEX IF EXISTS dds.{idx_name};')

    for idx_name, cols in EXPECTED_FACT_INDEXES:
        _run_step(
            f'create_index_{idx_name}',
            f'CREATE INDEX IF NOT EXISTS {idx_name} ON dds."FactTaxiTrip" {cols};',
        )

    # 4. Restore & VALIDATE all 11 Foreign Keys
    for fk_name, col, ref_target in EXPECTED_FACT_FKS:
        existing = existing_cons.get(fk_name.lower())
        if existing is None:
            _run_step(
                f'add_validate_{fk_name}',
                f'ALTER TABLE dds."FactTaxiTrip" ADD CONSTRAINT "{fk_name}" FOREIGN KEY ({col}) REFERENCES {ref_target} NOT VALID; '
                f'ALTER TABLE dds."FactTaxiTrip" VALIDATE CONSTRAINT "{fk_name}";',
            )
        elif not existing[1]:
            actual_name = existing[0]
            _run_step(
                f'validate_{actual_name}',
                f'ALTER TABLE dds."FactTaxiTrip" VALIDATE CONSTRAINT "{actual_name}";',
            )

    _run_step('analyze_fact', 'ANALYZE dds."FactTaxiTrip";')
    total_dur = round(time.time() - t0, 2)
    print(f"[RESTORE] Hoàn tất dựng PK, Index & FK trong {total_dur}s.", flush=True)
    return {
        'duration_seconds': total_dur,
        'steps_executed': len(step_timings),
        'step_timings': step_timings,
    }


def plan_backfill_files(conn, df_manifest: pd.DataFrame, force_reload: bool = False) -> tuple[list[dict], list[dict]]:
    """
    Classify scanned files into (to_load, skipped) by comparing footer total_rows
    against actual Fact + Quarantine rows for the exact file SHA-256.
    """
    to_load = []
    skipped = []

    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute('SELECT file_name, file_id FROM meta.file_manifest;')
        file_id_by_name = {r['file_name']: int(r['file_id']) for r in cur.fetchall()}

        # Một lần quét GROUP BY duy nhất thay vì N lần quét toàn bảng Fact khi resume/idempotent
        fact_counts: dict[int, int] = {}
        quar_counts: dict[tuple[str, str], int] = {}
        if not force_reload:
            cur.execute(
                """
                SELECT "SourceFileID" AS file_id, COUNT(*) AS cnt
                FROM dds."FactTaxiTrip"
                GROUP BY "SourceFileID";
                """
            )
            fact_counts = {int(r['file_id']): int(r['cnt']) for r in cur.fetchall() if r['file_id'] is not None}

            cur.execute(
                """
                SELECT source_file_name, source_file_sha256, COUNT(*) AS q_cnt
                FROM staging.quarantine
                GROUP BY source_file_name, source_file_sha256;
                """
            )
            quar_counts = {
                (str(r['source_file_name']), str(r['source_file_sha256'])): int(r['q_cnt'])
                for r in cur.fetchall()
            }

        for _, row in df_manifest.iterrows():
            rec = {
                'file_id': int(row['file_id']) if pd.notna(row.get('file_id')) else None,
                'file_name': str(row['file_name']),
                'file_path': str(row['file_path']),
                'file_sha256': str(row['file_sha256']),
                'file_size_mb': float(row['file_size_mb']) if pd.notna(row.get('file_size_mb')) else 0.0,
                'total_rows': int(row['total_rows']),
                'source_schema_version': str(row['source_schema_version']),
                'action_status': str(row.get('action_status', 'PENDING')),
                'error_message': None if pd.isna(row.get('error_message')) else str(row.get('error_message')),
            }
            fname = rec['file_name']
            fsha = rec['file_sha256']
            expected_total = rec['total_rows']

            if rec.get('action_status') == 'FAILED':
                raise RuntimeError(f"File {fname} vi phạm schema: {rec.get('error_message')}")

            rec['file_id'] = file_id_by_name.get(fname)
            fact_cnt = fact_counts.get(rec['file_id'], 0) if rec['file_id'] is not None else 0
            quar_cnt = quar_counts.get((fname, fsha), 0)

            if not force_reload and expected_total > 0 and (fact_cnt + quar_cnt == expected_total):
                status = 'PUBLISHED' if quar_cnt == 0 else 'COMPLETED_WITH_QUARANTINE'
                cur.execute(
                    """
                    UPDATE meta.file_manifest
                    SET load_status = %s,
                        staged_rows = %s,
                        fact_rows = %s,
                        quarantine_rows = %s,
                        last_updated_at = CURRENT_TIMESTAMP
                    WHERE file_name = %s
                    """,
                    (status, expected_total, fact_cnt, quar_cnt, fname),
                )
                rec['fact_rows'] = fact_cnt
                rec['quarantine_rows'] = quar_cnt
                skipped.append(rec)
                print(
                    f"  [RESUME-SKIP] {fname}: Fact={fact_cnt:,} + Quarantine={quar_cnt:,} == Footer={expected_total:,}.",
                    flush=True,
                )
            else:
                to_load.append(rec)
    conn.commit()
    return to_load, skipped


def load_single_file_bulk(conn, file_record: dict, idx: int, total_files: int) -> dict:
    """
    Load one Parquet file in Safe-LOGGED Bulk mode:
      1. TRUNCATE staging & delete any partial Fact rows for this file
      2. PyArrow 100k chunk COPY into staging.raw_yellow_trips
      3. ANALYZE staging.raw_yellow_trips (prevents stale planner stats)
      4. dbt run FactTaxiTrip (s03_fast_append=true, scoped to source_file_name)
      5. Run UP02 refresh_quarantine_for_staged_files if Fact < Footer or stale quarantine exists
      6. Hard reconciliation check: Fact + Quarantine == Footer; mark FACT_LOADED
    """
    fname = file_record['file_name']
    fsha = file_record['file_sha256']
    file_id = file_record.get('file_id')
    expected_total = int(file_record['total_rows'])
    f_t0 = time.time()
    print(f"\n--- [{idx}/{total_files}] ĐANG NẠP: {fname} ({expected_total:,} dòng) ---", flush=True)

    # 1. Clean staging & any previous partial rows for this file in Fact
    with conn.cursor() as cur:
        if file_id is None:
            cur.execute('SELECT file_id FROM meta.file_manifest WHERE file_name = %s;', (fname,))
            fm_r = cur.fetchone()
            file_id = int(fm_r[0]) if fm_r else None
        cur.execute('TRUNCATE TABLE staging.raw_yellow_trips;')
        if file_id is not None:
            cur.execute('DELETE FROM dds."FactTaxiTrip" WHERE "SourceFileID" = %s;', (file_id,))
        cur.execute(
            """
            UPDATE meta.file_manifest
            SET load_status = 'PROCESSING',
                fact_rows = 0,
                error_message = NULL,
                last_updated_at = CURRENT_TIMESTAMP
            WHERE file_name = %s
            """,
            (fname,),
        )
    conn.commit()

    # 2. Stream Parquet chunks into staging.raw_yellow_trips
    single_df = pd.DataFrame([file_record])
    single_df['action_status'] = 'PENDING'
    export_parquet_batches_to_staging(
        single_df,
        batch_size=100000,
        force_reload=True,
        truncate_staging=True,
        pipeline_name=PIPELINE_NAME,
        track_step_run=False,
    )

    # Read back batch_id written by exporter and transition manifest to STAGED + ANALYZE
    with conn.cursor() as cur:
        cur.execute('SELECT current_batch_id FROM meta.file_manifest WHERE file_name = %s;', (fname,))
        batch_row = cur.fetchone()
        batch_id = batch_row[0] if batch_row else None
        cur.execute(
            """
            UPDATE meta.file_manifest
            SET load_status = 'STAGED',
                staged_rows = %s,
                last_updated_at = CURRENT_TIMESTAMP
            WHERE file_name = %s
            """,
            (expected_total, fname),
        )
        cur.execute('ANALYZE staging.raw_yellow_trips;')
    conn.commit()

    # 3. Fast-append FactTaxiTrip scoped to this single file
    dbt_vars = json.dumps({'source_file_name': fname, 's03_fast_append': True})
    run_dbt_cmd(
        ['dbt', 'run', '--select', 'FactTaxiTrip', '--vars', dbt_vars, '--profiles-dir', '.'],
        desc=f'Fast Append FactTaxiTrip cho {fname}',
    )

    # 4. Reconcile Fact + Quarantine == Footer (invoke UP02 macro when needed)
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT COUNT(*) AS fact_cnt
            FROM dds."FactTaxiTrip"
            WHERE "SourceFileID" = %s
            """,
            (file_id,),
        )
        fact_cnt = int(cur.fetchone()['fact_cnt'])

        cur.execute(
            'SELECT COUNT(*) AS quar_cnt FROM staging.quarantine WHERE source_file_name = %s;',
            (fname,),
        )
        quar_cnt = int(cur.fetchone()['quar_cnt'])
    conn.commit()

    if fact_cnt != expected_total or quar_cnt > 0:
        run_dbt_cmd(
            ['dbt', 'run-operation', 'refresh_quarantine_for_staged_files', '--profiles-dir', '.'],
            desc=f'UP02 refresh_quarantine cho {fname}',
        )
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT COUNT(*) AS quar_cnt
                FROM staging.quarantine
                WHERE source_file_name = %s AND source_file_sha256 = %s
                """,
                (fname, fsha),
            )
            quar_cnt = int(cur.fetchone()['quar_cnt'])
        conn.commit()

    if fact_cnt + quar_cnt != expected_total:
        err = (
            f"ĐỐI SOÁT LỆCH trên {fname}: Footer={expected_total:,} != "
            f"Fact({fact_cnt:,}) + Quarantine({quar_cnt:,})"
        )
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE meta.file_manifest
                SET load_status = 'MISMATCH',
                    fact_rows = %s,
                    quarantine_rows = %s,
                    error_message = %s,
                    last_updated_at = CURRENT_TIMESTAMP
                WHERE file_name = %s
                """,
                (fact_cnt, quar_cnt, err, fname),
            )
        conn.commit()
        raise RuntimeError(err)

    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE meta.file_manifest
            SET load_status = 'FACT_LOADED',
                staged_rows = %s,
                fact_rows = %s,
                quarantine_rows = %s,
                error_message = NULL,
                last_updated_at = CURRENT_TIMESTAMP
            WHERE file_name = %s
            """,
            (expected_total, fact_cnt, quar_cnt, fname),
        )
    conn.commit()

    dur = round(time.time() - f_t0, 2)
    print(
        f"--- [HOÀN TẤT {idx}/{total_files}] {fname}: Fact={fact_cnt:,}, Quarantine={quar_cnt:,} trong {dur}s ---",
        flush=True,
    )
    return {
        'file_id': file_record.get('file_id'),
        'file_name': fname,
        'file_sha256': fsha,
        'source_schema_version': file_record.get('source_schema_version'),
        'batch_id': batch_id,
        'footer_rows': expected_total,
        'fact_rows': fact_cnt,
        'quarantine_rows': quar_cnt,
        'elapsed_seconds': dur,
    }


def verify_handover_gate(conn, target_file_names: list[str], allow_quarantine: bool = True) -> dict:
    """
    Dynamic Handover Verification Gate over target_file_names (zero hard-coded 36/108M):
      1. FactTaxiTrip is LOGGED (relpersistence = 'p')
      2. Exactly 3 essential B-Tree indexes exist (1 PK + PickupDateKey + PickupZoneKey; no temp/legacy indexes)
      3. 1 PK + 11 FKs exist and all are convalidated = true (0 Orphan FKs; no redundant uq_fact_source_lineage)
      4. Every target file reconciles individually: Fact + Quarantine == Footer total_rows
      5. Seal manifest status -> PUBLISHED / COMPLETED_WITH_QUARANTINE
    """
    if not target_file_names:
        raise RuntimeError('Handover FAIL: Không có tệp nào trong phạm vi kiểm chứng!')

    expected_idx_total = len(EXPECTED_FACT_INDEXES) + 1
    phys = inspect_fact_physical_state(conn)
    if phys['relpersistence'] != 'p':
        raise RuntimeError(f"Handover FAIL: FactTaxiTrip chưa ở chế độ LOGGED (relpersistence={phys['relpersistence']})")
    if phys['has_temp_source_file_idx']:
        raise RuntimeError('Handover FAIL: Vẫn còn tồn tại index tạm idx_fact_temp_source_file!')
    if phys['legacy_index_count'] > 0 or phys['unique_lineage_exists']:
        raise RuntimeError(
            f"Handover FAIL: Còn ràng buộc/index cũ chưa tinh gọn "
            f"(uq_lineage={phys['unique_lineage_exists']}, legacy_indexes={phys['legacy_index_count']})"
        )
    if phys['index_count'] != expected_idx_total:
        raise RuntimeError(f"Handover FAIL: Sai số lượng indexes trên FactTaxiTrip ({phys['index_count']}/{expected_idx_total})")
    if not (phys['pk_exists'] and phys['fk_all_valid']):
        raise RuntimeError(
            f"Handover FAIL: Ràng buộc chưa đầy đủ/chưa validate "
            f"(pk={phys['pk_exists']}, fks={phys['fk_count']}/11, valid={phys['fk_all_valid']})"
        )

    total_footer = 0
    total_fact = 0
    total_quar = 0
    mismatches = []

    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT file_id, file_name, file_sha256, total_rows, load_status
            FROM meta.file_manifest
            WHERE file_name = ANY(%s)
            ORDER BY file_name;
            """,
            (target_file_names,),
        )
        manifest_rows = cur.fetchall()
        if len(manifest_rows) != len(set(target_file_names)):
            raise RuntimeError(
                f"Handover FAIL: Thiếu bản ghi trong meta.file_manifest ({len(manifest_rows)}/{len(set(target_file_names))})"
            )

        target_file_ids = [int(r['file_id']) for r in manifest_rows]
        cur.execute(
            """
            SELECT "SourceFileID" AS file_id, COUNT(*) AS cnt
            FROM dds."FactTaxiTrip"
            WHERE "SourceFileID" = ANY(%s)
            GROUP BY "SourceFileID";
            """,
            (target_file_ids,),
        )
        fact_counts = {int(row['file_id']): int(row['cnt']) for row in cur.fetchall()}

        cur.execute(
            """
            SELECT source_file_name, source_file_sha256, COUNT(*) AS cnt
            FROM staging.quarantine
            WHERE source_file_name = ANY(%s)
            GROUP BY source_file_name, source_file_sha256;
            """,
            (target_file_names,),
        )
        quar_counts = {
            (str(row['source_file_name']), str(row['source_file_sha256'])): int(row['cnt'])
            for row in cur.fetchall()
        }

        for r in manifest_rows:
            fname = r['file_name']
            fsha = r['file_sha256']
            expected = int(r['total_rows'] or 0)
            f_cnt = fact_counts.get(int(r['file_id']), 0)
            q_cnt = quar_counts.get((fname, fsha), 0)

            total_footer += expected
            total_fact += f_cnt
            total_quar += q_cnt

            if f_cnt + q_cnt != expected or expected <= 0:
                mismatches.append(f"{fname}: footer={expected}, fact={f_cnt}, quar={q_cnt}")

        if mismatches:
            raise RuntimeError('Handover FAIL: Lệch đối soát từng file: ' + '; '.join(mismatches[:5]))

        if not allow_quarantine and total_quar > 0:
            raise RuntimeError(f"Handover FAIL: Phát hiện {total_quar:,} dòng quarantine (allow_quarantine=False)")

        # Seal all verified files to PUBLISHED or COMPLETED_WITH_QUARANTINE
        for r in manifest_rows:
            fname = r['file_name']
            fsha = r['file_sha256']
            expected = int(r['total_rows'])
            f_cnt = fact_counts.get(int(r['file_id']), 0)
            q_cnt = quar_counts.get((fname, fsha), 0)
            final_status = 'PUBLISHED' if q_cnt == 0 else 'COMPLETED_WITH_QUARANTINE'
            cur.execute(
                """
                UPDATE meta.file_manifest
                SET load_status = %s,
                    staged_rows = %s,
                    fact_rows = %s,
                    quarantine_rows = %s,
                    error_message = NULL,
                    last_updated_at = CURRENT_TIMESTAMP
                WHERE file_name = %s
                """,
                (final_status, expected, f_cnt, q_cnt, fname),
            )
    conn.commit()

    return {
        'gate_status': 'PASS',
        'relpersistence': phys['relpersistence'],
        'indexes': phys['index_count'],
        'constraints': phys['constraint_count'],
        'fk_count': phys['fk_count'],
        'fk_all_valid': phys['fk_all_valid'],
        'target_files': len(manifest_rows),
        'footer_rows': total_footer,
        'fact_rows': total_fact,
        'quarantine_rows': total_quar,
    }
