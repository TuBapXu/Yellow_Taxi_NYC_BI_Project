-- Kiểm thử tính duy nhất của cặp Lineage (SourceFileID, SourceRowNumber) trên Fact v1.3.
-- Tận dụng dải khóa chính BIGINT tăng dần [YYYYMM*10^9, (YYYYMM+1)*10^9) để quét Index PK
-- đúng phạm vi các tệp đang có trong Staging (nếu Staging trống thì kiểm tra toàn bộ bảng Fact).
with staged_files as (
    select distinct
        m.file_id,
        case
            when m.file_name ~ '(19|20)[0-9]{2}[-_](0[1-9]|1[0-2])' then
                regexp_replace(
                    substring(m.file_name from '((?:19|20)[0-9]{2}[-_](?:0[1-9]|1[0-2]))'),
                    '[-_]', '', 'g'
                )::bigint * 1000000000::bigint
            else '-9223372036854775808'::bigint
        end as min_trip_key,
        case
            when m.file_name ~ '(19|20)[0-9]{2}[-_](0[1-9]|1[0-2])' then
                (regexp_replace(
                    substring(m.file_name from '((?:19|20)[0-9]{2}[-_](?:0[1-9]|1[0-2]))'),
                    '[-_]', '', 'g'
                )::bigint + 1) * 1000000000::bigint - 1
            else 9223372036854775807::bigint
        end as max_trip_key
    from {{ ref('stg_trips_flagged') }} s
    join meta.file_manifest m on m.file_name = s.source_file_name
),
scoped_fact as (
    select f."SourceFileID", f."SourceRowNumber"
    from staged_files sf
    join {{ ref('FactTaxiTrip') }} f
      on f."TripKey" between sf.min_trip_key and sf.max_trip_key
     and f."SourceFileID" = sf.file_id
    union all
    select f."SourceFileID", f."SourceRowNumber"
    from {{ ref('FactTaxiTrip') }} f
    where not exists (select 1 from staged_files)
)
select
    "SourceFileID",
    "SourceRowNumber",
    count(*) as duplicate_count
from scoped_fact
group by "SourceFileID", "SourceRowNumber"
having count(*) > 1
