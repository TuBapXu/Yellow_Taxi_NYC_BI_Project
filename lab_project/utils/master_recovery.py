"""UP04: Crash recovery for stale master_etl_pipeline batches."""
from lab_project.utils.step_tracker import get_pg_conn, track_step

STALE_STATUSES = ('PROCESSING', 'STAGED', 'FACT_LOADED', 'AUDITED')


def recover_stale_master_batches(run_id: str, pipeline_name: str = 'master_etl_pipeline') -> list[dict]:
    recovered = []
    with track_step(pipeline_name, run_id, 'recover_stale_batches') as step:
        conn = get_pg_conn()
        try:
            with conn.cursor() as cur:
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
            details={'recovered_files': recovered},
        )
    if recovered:
        print(f"[UP04 RECOVERY] Đã rollback {len(recovered)} tệp treo về PENDING: {[r['file_name'] for r in recovered]}")
    return recovered