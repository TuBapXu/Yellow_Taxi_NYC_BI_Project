{{ config(enabled=not var('integration_acceptance', false)) }}
-- Đối soát số dòng và tổng tiền giữa Fact và Staging theo từng file nguồn hiện có trong Staging.
-- Ghi chú: Trong kiến trúc Transient Staging Buffer, Staging chỉ lưu file đang xử lý.
-- Phép đối soát này chỉ so sánh các file đang có mặt trong Staging.
with stg_summary as (
    select
        source_file_name as source_file,
        count(*) as stg_rows,
        round(coalesce(sum(total_amount), 0), 2) as stg_amount
    from {{ ref('stg_trips_flagged') }}
    group by source_file_name
),
fact_summary as (
    select
        m.file_name as source_file,
        count(*) as fact_rows,
        round(coalesce(sum(f."TotalAmount"), 0), 2) as fact_amount
    from {{ ref('FactTaxiTrip') }} f
    join meta.file_manifest m on m.file_id = f."SourceFileID"
    where m.file_name in (select distinct source_file from stg_summary)
    group by m.file_name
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
