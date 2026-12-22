{{ config(
    materialized='view',
    alias='dim_month'
) }}

-- Chiều tháng chung cho toàn bộ các bảng mart (slicer Năm / Tháng ở Power BI)
select distinct
    case
        when "DateKey" = 0 then 0
        else ("YearNumber" * 100 + "MonthNumber")::int
    end as month_key,
    "YearNumber"::int as year_number,
    "MonthNumber"::int as month_number,
    "YearMonth"::varchar(7) as year_month,
    case
        when "DateKey" = 0 then date '1900-01-01'
        else date_trunc('month', "FullDate")::date
    end as month_start_date
from {{ ref('DimDate') }}
order by 1
