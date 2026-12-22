{{ config(
    materialized='view',
    alias='dim_hour'
) }}

-- Chiều giờ thu gọn từ DimTime (25 dòng: -1 = Unknown, 0..23 = giờ trong ngày)
select distinct
    "HourNumber"::int as hour_key,
    case
        when "HourNumber" < 0 then 'Unknown'
        else lpad("HourNumber"::text, 2, '0') || ':00'
    end::varchar(10) as hour_label,
    "TimeBand"::varchar(10) as time_band
from {{ ref('DimTime') }}
order by 1
