{{ config(enabled=not var('integration_acceptance', false)) }}
-- Đối soát số dòng và tổng tiền giữa Fact và Staging theo từng file nguồn hiện có trong Staging.
-- Ghi chú: Trong kiến trúc Transient Staging Buffer, Staging chỉ lưu file đang xử lý.
-- Phép đối soát này chỉ so sánh các file đang có mặt trong Staging.
with stg_summary as (
    select
        source_file_name as source_file,
        count(*) as stg_rows,
        round(coalesce(sum(total_amount), 0), 2) as stg_amount,
        case
            when source_file_name ~ '(19|20)[0-9]{2}[-_](0[1-9]|1[0-2])' then
                regexp_replace(
                    substring(source_file_name from '((?:19|20)[0-9]{2}[-_](?:0[1-9]|1[0-2]))'),
                    '[-_]', '', 'g'
                )::bigint * 1000000000::bigint
            else '-9223372036854775808'::bigint
        end as min_trip_key,
        case
            when source_file_name ~ '(19|20)[0-9]{2}[-_](0[1-9]|1[0-2])' then
                (regexp_replace(
                    substring(source_file_name from '((?:19|20)[0-9]{2}[-_](?:0[1-9]|1[0-2]))'),
                    '[-_]', '', 'g'
                )::bigint + 1) * 1000000000::bigint - 1
            else 9223372036854775807::bigint
        end as max_trip_key
    from {{ ref('stg_trips_flagged') }}
    group by source_file_name
),
fact_summary as (
    select
        s.source_file,
        count(*) as fact_rows,
        round(coalesce(sum(f."TotalAmount"), 0), 2) as fact_amount
    from stg_summary s
    join meta.file_manifest m on m.file_name = s.source_file
    join {{ ref('FactTaxiTrip') }} f
      on f."TripKey" between s.min_trip_key and s.max_trip_key
     and f."SourceFileID" = m.file_id
    group by s.source_file
)

select
    s.source_file,
    f.fact_rows,
    s.stg_rows,
    f.fact_amount,
    s.stg_amount
from stg_summary s
left join fact_summary f on f.source_file = s.source_file
where f.fact_rows is distinct from s.stg_rows
   or f.fact_amount is distinct from s.stg_amount
