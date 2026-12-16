{{ config(enabled=not var('b01_use_mock', false)) }}
-- UP02 (nbinh): với các file đang ở staging, staging.quarantine phải chứa đúng các dòng lỗi ép kiểu, không thiếu, không
-- thừa, không trùng. FAIL nghĩa là bước refresh_quarantine_for_staged_files chưa chạy hoặc chạy dở.
with rejects as (
    select source_file_name, source_file_sha256, source_row_number, quarantine_reason
    from {{ ref('stg_yellow_trips_rejects') }}
),
quarantined as (
    select q.source_file_name, q.source_file_sha256, q.source_row_number, q.quarantine_reason
    from {{ source('staging', 'quarantine') }} q
    where q.source_file_name in (select distinct source_file_name from {{ source('staging', 'raw_yellow_trips') }})
)
select 'MISSING_IN_QUARANTINE' as problem, m.* from (select * from rejects except all select * from quarantined) m
union all
select 'STALE_OR_DUPLICATE_IN_QUARANTINE', s.* from (select * from quarantined except all select * from rejects) s
