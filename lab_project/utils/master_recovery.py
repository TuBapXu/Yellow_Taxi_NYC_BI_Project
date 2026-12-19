"""UP04/UP05: Crash recovery for stale master_etl_pipeline batches, zombie PG backends, and stuck steps."""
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


def recover_stale_master_batches(run_id: str, pipeline_name: str = 'master_etl_pipeline') -> list[dict]:
    recovered = []
    closed_running_steps = 0
    terminated_backends = []
    with track_step(pipeline_name, run_id, 'recover_stale_batches') as step:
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
                    SELECT file_id, file_name, load_status, current_batch_id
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
                                'Aborted: recovered after process crash / power loss (UP04/UP05)'
                            )
                        WHERE pipeline_name = %s
                          AND run_id <> %s
                          AND status = 'RUNNING'
                        """,
                        (pipeline_name, run_id),
                    )
                    closed_running_steps = cur.rowcount

                # 4. Rollback moi tep treo o trang thai do dang
                for file_id, file_name, old_status, batch_id in stale_rows:
                    if batch_id:
                        cur.execute(
                            "DELETE FROM staging.raw_yellow_trips WHERE load_batch_id = %s OR source_file_name = %s",
                            (batch_id, file_name),
                        )
                        cur.execute(
                            "DELETE FROM staging.quarantine WHERE load_batch_id = %s OR source_file_name = %s",
                            (batch_id, file_name),
                        )
                        cur.execute(
                            'DELETE FROM dds."FactTaxiTrip" WHERE "LoadBatchID" = %s OR "SourceFileName" = %s',
                            (batch_id, file_name),
                        )
                        cur.execute(
                            """
                            UPDATE meta.batch_log
                            SET batch_status = 'FAILED',
                                finished_at = COALESCE(finished_at, clock_timestamp()),
                                error_message = COALESCE(error_message, 'Recovered after crash (UP04)')
                            WHERE batch_id = %s AND batch_status = 'STARTED'
                            """,
                            (batch_id,),
                        )
                    else:
                        cur.execute("DELETE FROM staging.raw_yellow_trips WHERE source_file_name = %s", (file_name,))
                        cur.execute("DELETE FROM staging.quarantine WHERE source_file_name = %s", (file_name,))
                        cur.execute('DELETE FROM dds."FactTaxiTrip" WHERE "SourceFileName" = %s', (file_name,))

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
                        (f"Auto-rolled back from {old_status} (batch={batch_id}) by UP04", file_id),
                    )
                    recovered.append({
                        'file_id': file_id,
                        'file_name': file_name,
                        'previous_status': old_status,
                        'rolled_back_batch_id': batch_id,
                    })
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

        step.set_metrics(
            rows_in=len(recovered),
            rows_out=len(recovered),
            details={
                'recovered_files': recovered,
                'closed_running_steps': closed_running_steps,
                'terminated_zombie_backends': terminated_backends,
            },
        )
    if recovered or closed_running_steps or terminated_backends:
        print(
            f"[UP04 RECOVERY] Đã rollback {len(recovered)} tệp treo về PENDING "
            f"({[r['file_name'] for r in recovered]}), đóng {closed_running_steps} step RUNNING mồ côi "
            f"và ngắt {len(terminated_backends)} zombie PG backend."
        )
    return recovered
