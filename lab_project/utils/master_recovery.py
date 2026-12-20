"""UP04/UP05+: Verified Stage-Level Checkpoint Resume & Crash Recovery for master_etl_pipeline.

Recovery behavior on stale manifest statuses ('PROCESSING', 'STAGED', 'FACT_LOADED', 'AUDITED'):
  - Always terminates zombie PostgreSQL ETL backends and closes orphaned RUNNING steps.
  - Default recovery_mode='resume' (Verify-before-Resume):
      * PROCESSING  : Always rolled back to PENDING (file reloaded cleanly from Staging).
      * STAGED      : Verified against staging.raw_yellow_trips (exact row count + SHA-256).
                      Preserved if intact (skip Parquet read & COPY); rolled back to PENDING if corrupt/missing.
      * FACT_LOADED : Verified against staging.raw_yellow_trips, staging.stg_trips_flagged,
                      dds."FactTaxiTrip" (row count, distinct TripKey, SHA-256) and staging.quarantine.
                      Preserved if intact (resume straight at Hard Gate); downgraded to STAGED if only
                      Fact/view is invalid while Staging is intact; rolled back to PENDING otherwise.
      * AUDITED     : Verified against dds."FactTaxiTrip" + staging.quarantine + manifest staged_rows.
                      Preserved if intact (resume straight at Publish + LSET); downgraded to STAGED
                      or rolled back to PENDING if invalid.
  - Optional recovery_mode='rollback' (or force_reload=True): rolls back all stale files to PENDING.
"""
from lab_project.utils.step_tracker import get_pg_conn, track_step

STALE_STATUSES = ('PROCESSING', 'STAGED', 'FACT_LOADED', 'AUDITED')


def _terminate_zombie_etl_backends(cur) -> list[dict]:
    """
    Sau su co cup dien / docker kill dot ngot, TCP peer chet khong gui FIN/RST
    nen cac backend PostgreSQL cua worker cu co the con giu AccessShareLock /
    RowExclusiveLock o trang thai 'idle in transaction' hoac dang chay dbt/COPY.
    Chi goi ham nay khi da xac nhan ton tai batch treo hoac step RUNNING mo coi.
    """
    cur.execute(
        """
        SELECT pid, state, LEFT(COALESCE(query, ''), 120) AS query_preview
        FROM pg_stat_activity
        WHERE datname = current_database()
          AND pid <> pg_backend_pid()
          AND backend_type = 'client backend'
          AND COALESCE(application_name, '') NOT ILIKE 'pgAdmin%'
          AND (
              state IN ('idle in transaction', 'idle in transaction (aborted)')
              OR (
                  state = 'active'
                  AND (
                      query ILIKE '%"app": "dbt"%'
                      OR query ILIKE '%COPY staging.raw_yellow_trips%'
                      OR query ILIKE '%FactTaxiTrip%'
                      OR query ILIKE '%stg_trips_flagged%'
                      OR query ILIKE '%raw_yellow_trips%'
                  )
              )
          )
        """
    )
    candidates = cur.fetchall()
    terminated = []
    for pid, state, query_preview in candidates:
        cur.execute("SELECT pg_terminate_backend(%s)", (pid,))
        ok = bool(cur.fetchone()[0])
        if ok:
            terminated.append({
                'pid': int(pid),
                'state': state,
                'query_preview': query_preview,
            })
    return terminated


def _verify_staging_checkpoint(cur, file_name: str, file_sha256: str, total_rows: int | None) -> tuple[bool, dict]:
    """Verify staging.raw_yellow_trips has 100% intact rows for file_name & file_sha256."""
    cur.execute(
        """
        SELECT COUNT(*) AS row_cnt,
               COUNT(*) FILTER (WHERE source_file_sha256 = %s) AS matching_sha_cnt,
               MIN(load_batch_id) AS sample_batch_id
        FROM staging.raw_yellow_trips
        WHERE source_file_name = %s
        """,
        (file_sha256, file_name),
    )
    row_cnt, matching_sha_cnt, sample_batch_id = cur.fetchone()
    row_cnt = int(row_cnt or 0)
    matching_sha_cnt = int(matching_sha_cnt or 0)
    expected = int(total_rows or 0)
    ok = expected > 0 and row_cnt == expected and matching_sha_cnt == expected
    return ok, {
        'staging_rows': row_cnt,
        'matching_sha_rows': matching_sha_cnt,
        'expected_rows': expected,
        'batch_id': sample_batch_id,
    }


def _verify_fact_checkpoint(
    cur,
    file_id: int,
    file_name: str,
    file_sha256: str,
    total_rows: int | None,
    manifest_fact_rows: int | None,
) -> tuple[bool, dict]:
    """Verify dds.FactTaxiTrip + staging.quarantine match total_rows with zero duplicates and matching SHA-256."""
    cur.execute(
        """
        SELECT COUNT(*) AS fact_cnt,
               COUNT(DISTINCT f."TripKey") AS distinct_trips,
               COUNT(*) FILTER (WHERE m.file_sha256 = %s) AS matching_sha_cnt,
               MIN(b.batch_id) AS sample_batch_id
        FROM dds."FactTaxiTrip" f
        JOIN meta.file_manifest m ON m.file_id = f."SourceFileID"
        LEFT JOIN meta.batch_log b ON b.batch_key = f."LoadBatchKey"
        WHERE f."SourceFileID" = %s
        """,
        (file_sha256, file_id),
    )
    fact_cnt, distinct_trips, fact_sha_cnt, sample_batch_id = cur.fetchone()
    fact_cnt = int(fact_cnt or 0)
    distinct_trips = int(distinct_trips or 0)
    fact_sha_cnt = int(fact_sha_cnt or 0)

    cur.execute(
        """
        SELECT COUNT(*) AS quar_cnt,
               COUNT(*) FILTER (WHERE source_file_sha256 = %s) AS matching_sha_cnt
        FROM staging.quarantine
        WHERE source_file_name = %s
        """,
        (file_sha256, file_name),
    )
    quar_cnt, quar_sha_cnt = cur.fetchone()
    quar_cnt = int(quar_cnt or 0)
    quar_sha_cnt = int(quar_sha_cnt or 0)

    expected = int(total_rows or 0)
    mf_fact = int(manifest_fact_rows or 0)

    ok = (
        expected > 0
        and fact_cnt == distinct_trips
        and fact_cnt == fact_sha_cnt
        and quar_cnt == quar_sha_cnt
        and (fact_cnt + quar_cnt == expected)
        and (mf_fact == 0 or fact_cnt == mf_fact)
    )
    return ok, {
        'fact_rows': fact_cnt,
        'distinct_trips': distinct_trips,
        'matching_fact_sha_rows': fact_sha_cnt,
        'quarantine_rows': quar_cnt,
        'matching_quar_sha_rows': quar_sha_cnt,
        'expected_rows': expected,
        'manifest_fact_rows': mf_fact,
        'batch_id': sample_batch_id,
    }


def _staging_flagged_view_exists(cur) -> bool:
    cur.execute("SELECT to_regclass('staging.stg_trips_flagged') IS NOT NULL;")
    return bool(cur.fetchone()[0])


def _rollback_file_to_pending(
    cur,
    *,
    file_id: int,
    file_name: str,
    old_status: str,
    batch_id: str | None,
    reason: str,
) -> dict:
    """Safely roll back ONLY this single file (never touches sibling files sharing a multi-file batch_id)."""
    cur.execute("DELETE FROM staging.raw_yellow_trips WHERE source_file_name = %s", (file_name,))
    cur.execute("DELETE FROM staging.quarantine WHERE source_file_name = %s", (file_name,))
    cur.execute('DELETE FROM dds."FactTaxiTrip" WHERE "SourceFileID" = %s', (file_id,))

    if batch_id:
        cur.execute(
            """
            UPDATE meta.batch_log
            SET batch_status = 'FAILED',
                finished_at = COALESCE(finished_at, clock_timestamp()),
                error_message = COALESCE(error_message, %s)
            WHERE batch_id = %s AND batch_status = 'STARTED'
            """,
            (f"Recovered after crash: {reason}", batch_id),
        )

    cur.execute(
        """
        UPDATE meta.file_manifest
        SET load_status = 'PENDING',
            current_batch_id = NULL,
            staged_rows = 0,
            fact_rows = 0,
            quarantine_rows = 0,
            last_updated_at = clock_timestamp(),
            error_message = %s
        WHERE file_id = %s
        """,
        (reason, file_id),
    )
    return {
        'file_id': int(file_id),
        'file_name': file_name,
        'previous_status': old_status,
        'new_status': 'PENDING',
        'action': 'ROLLBACK_TO_PENDING',
        'reason': reason,
        'rolled_back_batch_id': batch_id,
    }


def _downgrade_file_to_staged(
    cur,
    *,
    file_id: int,
    file_name: str,
    old_status: str,
    batch_id: str | None,
    expected_rows: int,
    stg_info: dict,
    reason: str,
) -> dict:
    """Preserve intact staging.raw_yellow_trips while cleaning invalid downstream Fact/Quarantine rows."""
    cur.execute("DELETE FROM staging.quarantine WHERE source_file_name = %s", (file_name,))
    cur.execute('DELETE FROM dds."FactTaxiTrip" WHERE "SourceFileID" = %s', (file_id,))

    effective_batch_id = batch_id or stg_info.get('batch_id')
    cur.execute(
        """
        UPDATE meta.file_manifest
        SET load_status = 'STAGED',
            current_batch_id = COALESCE(current_batch_id, %s),
            staged_rows = %s,
            fact_rows = 0,
            quarantine_rows = 0,
            last_updated_at = clock_timestamp(),
            error_message = %s
        WHERE file_id = %s
        """,
        (effective_batch_id, expected_rows, reason, file_id),
    )
    return {
        'file_id': int(file_id),
        'file_name': file_name,
        'previous_status': old_status,
        'checkpoint_status': 'STAGED',
        'action': 'DOWNGRADE_TO_STAGED',
        'reason': reason,
        'batch_id': effective_batch_id,
        'verification': stg_info,
    }


def recover_stale_master_batches(
    run_id: str,
    pipeline_name: str = 'master_etl_pipeline',
    recovery_mode: str = 'resume',
) -> dict:
    """
    Verify and recover stale batches/checkpoints for master_etl_pipeline.
    Returns summary dict with rolled-back files, preserved resume checkpoints,
    closed orphan RUNNING steps, and terminated zombie PG backends.
    """
    mode = str(recovery_mode or 'resume').strip().lower()
    if mode not in ('resume', 'rollback'):
        raise ValueError(f"Unsupported recovery_mode={recovery_mode!r}; expected 'resume' or 'rollback'.")

    recovered_files: list[dict] = []
    resumed_checkpoints: list[dict] = []
    closed_running_steps = 0
    closed_started_batches = 0
    terminated_backends: list[dict] = []

    with track_step(
        pipeline_name,
        run_id,
        'recover_stale_batches',
        details={'recovery_mode': mode},
    ) as step:
        conn = get_pg_conn()
        try:
            with conn.cursor() as cur:
                # 1. Kiem tra truoc xem co step RUNNING mo coi hay tep treo nao khong
                cur.execute(
                    """
                    SELECT COUNT(*)
                    FROM meta.pipeline_step_run
                    WHERE pipeline_name = %s
                      AND run_id <> %s
                      AND status = 'RUNNING'
                    """,
                    (pipeline_name, run_id),
                )
                orphan_running_cnt = int(cur.fetchone()[0])

                cur.execute(
                    """
                    SELECT file_id, file_name, file_sha256, total_rows,
                           load_status, current_batch_id,
                           staged_rows, fact_rows, quarantine_rows
                    FROM meta.file_manifest
                    WHERE load_status = ANY(%s)
                    ORDER BY file_id
                    """,
                    (list(STALE_STATUSES),),
                )
                stale_rows = cur.fetchall()

                # 2. Chi don zombie PG backends khi thuc su phat hien su co crash/treo
                if orphan_running_cnt > 0 or stale_rows:
                    terminated_backends = _terminate_zombie_etl_backends(cur)

                # 3. Dong cac buoc RUNNING bi mo coi tu nhung run_id truoc da crash/cup dien
                if orphan_running_cnt > 0:
                    cur.execute(
                        """
                        UPDATE meta.pipeline_step_run
                        SET status = 'FAILED',
                            finished_at = GREATEST(clock_timestamp(), started_at),
                            error_message = COALESCE(
                                NULLIF(btrim(error_message), ''),
                                'Aborted: recovered after process crash / power loss (Stage-Level Resume)'
                            )
                        WHERE pipeline_name = %s
                          AND run_id <> %s
                          AND status = 'RUNNING'
                        """,
                        (pipeline_name, run_id),
                    )
                    closed_running_steps = cur.rowcount

                # 4. Danh gia tung tep o trang thai do dang theo Verify-before-Resume
                has_flagged_view = _staging_flagged_view_exists(cur) if stale_rows else False

                for (
                    file_id,
                    file_name,
                    file_sha256,
                    total_rows,
                    old_status,
                    batch_id,
                    mf_staged_rows,
                    mf_fact_rows,
                    mf_quar_rows,
                ) in stale_rows:
                    if mode == 'rollback' or old_status == 'PROCESSING':
                        reason = (
                            f"Forced rollback from {old_status} (batch={batch_id}, mode=rollback)"
                            if mode == 'rollback'
                            else f"Auto-rolled back unfinished PROCESSING file (batch={batch_id}) to PENDING"
                        )
                        recovered_files.append(
                            _rollback_file_to_pending(
                                cur,
                                file_id=file_id,
                                file_name=file_name,
                                old_status=old_status,
                                batch_id=batch_id,
                                reason=reason,
                            )
                        )
                        continue

                    if old_status == 'STAGED':
                        stg_ok, stg_info = _verify_staging_checkpoint(cur, file_name, file_sha256, total_rows)
                        if stg_ok:
                            # Clean any unexpected stray Fact rows if crash occurred right after Fact write
                            cur.execute(
                                'SELECT EXISTS (SELECT 1 FROM dds."FactTaxiTrip" WHERE "SourceFileID" = %s)',
                                (file_id,),
                            )
                            if bool(cur.fetchone()[0]):
                                cur.execute('DELETE FROM dds."FactTaxiTrip" WHERE "SourceFileID" = %s', (file_id,))

                            effective_batch_id = batch_id or stg_info.get('batch_id')
                            cur.execute(
                                """
                                UPDATE meta.file_manifest
                                SET current_batch_id = COALESCE(current_batch_id, %s),
                                    staged_rows = %s,
                                    fact_rows = 0,
                                    last_updated_at = clock_timestamp(),
                                    error_message = NULL
                                WHERE file_id = %s
                                """,
                                (effective_batch_id, int(total_rows), file_id),
                            )
                            resumed_checkpoints.append({
                                'file_id': int(file_id),
                                'file_name': file_name,
                                'previous_status': 'STAGED',
                                'checkpoint_status': 'STAGED',
                                'action': 'RESUME_FROM_STAGED',
                                'reason': f"Verified intact staging checkpoint ({stg_info['staging_rows']:,} rows)",
                                'batch_id': effective_batch_id,
                                'verification': stg_info,
                            })
                        else:
                            reason = (
                                f"Checkpoint STAGED invalid (staging_rows={stg_info['staging_rows']}, "
                                f"matching_sha={stg_info['matching_sha_rows']}, expected={stg_info['expected_rows']}) "
                                "-> fallback rollback to PENDING"
                            )
                            recovered_files.append(
                                _rollback_file_to_pending(
                                    cur,
                                    file_id=file_id,
                                    file_name=file_name,
                                    old_status=old_status,
                                    batch_id=batch_id,
                                    reason=reason,
                                )
                            )
                        continue

                    if old_status == 'FACT_LOADED':
                        stg_ok, stg_info = _verify_staging_checkpoint(cur, file_name, file_sha256, total_rows)
                        fact_ok, fact_info = _verify_fact_checkpoint(
                            cur, file_id, file_name, file_sha256, total_rows, mf_fact_rows
                        )
                        if stg_ok and fact_ok and has_flagged_view:
                            effective_batch_id = batch_id or fact_info.get('batch_id') or stg_info.get('batch_id')
                            cur.execute(
                                """
                                UPDATE meta.file_manifest
                                SET current_batch_id = COALESCE(current_batch_id, %s),
                                    staged_rows = %s,
                                    fact_rows = %s,
                                    quarantine_rows = %s,
                                    last_updated_at = clock_timestamp(),
                                    error_message = NULL
                                WHERE file_id = %s
                                """,
                                (
                                    effective_batch_id,
                                    int(total_rows),
                                    fact_info['fact_rows'],
                                    fact_info['quarantine_rows'],
                                    file_id,
                                ),
                            )
                            resumed_checkpoints.append({
                                'file_id': int(file_id),
                                'file_name': file_name,
                                'previous_status': 'FACT_LOADED',
                                'checkpoint_status': 'FACT_LOADED',
                                'action': 'RESUME_FROM_FACT_LOADED',
                                'reason': (
                                    f"Verified intact Fact+Staging checkpoint "
                                    f"(fact={fact_info['fact_rows']:,}, quarantine={fact_info['quarantine_rows']:,})"
                                ),
                                'batch_id': effective_batch_id,
                                'verification': {'staging': stg_info, 'fact': fact_info, 'flagged_view': True},
                            })
                        elif stg_ok:
                            reason = (
                                f"Checkpoint FACT_LOADED invalid (fact_ok={fact_ok}, flagged_view={has_flagged_view}, "
                                f"fact_rows={fact_info['fact_rows']}, quar_rows={fact_info['quarantine_rows']}, "
                                f"expected={fact_info['expected_rows']}) while Staging intact -> downgraded to STAGED"
                            )
                            resumed_checkpoints.append(
                                _downgrade_file_to_staged(
                                    cur,
                                    file_id=file_id,
                                    file_name=file_name,
                                    old_status=old_status,
                                    batch_id=batch_id,
                                    expected_rows=int(total_rows),
                                    stg_info=stg_info,
                                    reason=reason,
                                )
                            )
                        else:
                            reason = (
                                f"Checkpoint FACT_LOADED invalid and Staging missing/corrupt "
                                f"(staging_rows={stg_info['staging_rows']}, fact_rows={fact_info['fact_rows']}, "
                                f"expected={stg_info['expected_rows']}) -> fallback rollback to PENDING"
                            )
                            recovered_files.append(
                                _rollback_file_to_pending(
                                    cur,
                                    file_id=file_id,
                                    file_name=file_name,
                                    old_status=old_status,
                                    batch_id=batch_id,
                                    reason=reason,
                                )
                            )
                        continue

                    if old_status == 'AUDITED':
                        fact_ok, fact_info = _verify_fact_checkpoint(
                            cur, file_id, file_name, file_sha256, total_rows, mf_fact_rows
                        )
                        staged_meta_ok = int(mf_staged_rows or 0) == int(total_rows or 0)
                        if fact_ok and staged_meta_ok:
                            effective_batch_id = batch_id or fact_info.get('batch_id')
                            cur.execute(
                                """
                                UPDATE meta.file_manifest
                                SET current_batch_id = COALESCE(current_batch_id, %s),
                                    fact_rows = %s,
                                    quarantine_rows = %s,
                                    last_updated_at = clock_timestamp(),
                                    error_message = NULL
                                WHERE file_id = %s
                                """,
                                (effective_batch_id, fact_info['fact_rows'], fact_info['quarantine_rows'], file_id),
                            )
                            resumed_checkpoints.append({
                                'file_id': int(file_id),
                                'file_name': file_name,
                                'previous_status': 'AUDITED',
                                'checkpoint_status': 'AUDITED',
                                'action': 'RESUME_FROM_AUDITED',
                                'reason': (
                                    f"Verified intact AUDITED checkpoint "
                                    f"(fact={fact_info['fact_rows']:,}, quarantine={fact_info['quarantine_rows']:,})"
                                ),
                                'batch_id': effective_batch_id,
                                'verification': {'fact': fact_info, 'manifest_staged_rows': int(mf_staged_rows or 0)},
                            })
                        else:
                            stg_ok, stg_info = _verify_staging_checkpoint(cur, file_name, file_sha256, total_rows)
                            if stg_ok:
                                reason = (
                                    f"Checkpoint AUDITED invalid (fact_ok={fact_ok}, staged_meta_ok={staged_meta_ok}) "
                                    "while Staging intact -> downgraded to STAGED"
                                )
                                resumed_checkpoints.append(
                                    _downgrade_file_to_staged(
                                        cur,
                                        file_id=file_id,
                                        file_name=file_name,
                                        old_status=old_status,
                                        batch_id=batch_id,
                                        expected_rows=int(total_rows),
                                        stg_info=stg_info,
                                        reason=reason,
                                    )
                                )
                            else:
                                reason = (
                                    f"Checkpoint AUDITED invalid and Staging missing/corrupt "
                                    f"(staging_rows={stg_info['staging_rows']}, fact_rows={fact_info['fact_rows']}) "
                                    "-> fallback rollback to PENDING"
                                )
                                recovered_files.append(
                                    _rollback_file_to_pending(
                                        cur,
                                        file_id=file_id,
                                        file_name=file_name,
                                        old_status=old_status,
                                        batch_id=batch_id,
                                        reason=reason,
                                    )
                                )

                # 5. Dong moi ban ghi batch_log con treo STARTED tu lan chay bi crash truoc
                cur.execute(
                    """
                    UPDATE meta.batch_log
                    SET batch_status = 'FAILED',
                        finished_at = COALESCE(finished_at, clock_timestamp()),
                        error_message = COALESCE(
                            error_message,
                            'Closed stale STARTED batch after crash recovery (Stage-Level Resume)'
                        )
                    WHERE pipeline_name = %s
                      AND batch_status = 'STARTED'
                    """,
                    (pipeline_name,),
                )
                closed_started_batches = cur.rowcount

            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

        step.set_metrics(
            rows_in=len(stale_rows),
            rows_out=len(recovered_files) + len(resumed_checkpoints),
            details={
                'recovery_mode': mode,
                'recovered_files': recovered_files,
                'resumed_checkpoints': resumed_checkpoints,
                'closed_running_steps': closed_running_steps,
                'closed_started_batches': closed_started_batches,
                'terminated_zombie_backends': terminated_backends,
            },
        )

    if recovered_files or resumed_checkpoints or closed_running_steps or terminated_backends:
        print(
            f"[CHECKPOINT RECOVERY ({mode})] "
            f"Giữ checkpoint để chạy tiếp: {len(resumed_checkpoints)} tệp "
            f"({[(r['file_name'], r['checkpoint_status']) for r in resumed_checkpoints]}) | "
            f"Rollback về PENDING: {len(recovered_files)} tệp "
            f"({[r['file_name'] for r in recovered_files]}) | "
            f"Đóng {closed_running_steps} step RUNNING mồ côi, "
            f"{closed_started_batches} batch STARTED treo, "
            f"ngắt {len(terminated_backends)} zombie PG backend."
        )

    return {
        'recovery_mode': mode,
        'recovered_files': recovered_files,
        'resumed_checkpoints': resumed_checkpoints,
        'closed_running_steps': closed_running_steps,
        'closed_started_batches': closed_started_batches,
        'terminated_zombie_backends': terminated_backends,
    }
