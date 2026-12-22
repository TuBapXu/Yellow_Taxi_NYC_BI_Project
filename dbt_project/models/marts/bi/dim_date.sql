{{ config(
    materialized='view',
    alias='dim_date'
) }}

-- Toàn bộ cột dds."DimDate" bổ sung month_key để nối dim_month -> dim_date (1-nhiều)
select
    "DateKey",
    "FullDate",
    "YearNumber",
    "YearMonth",
    "MonthNumber",
    "MonthName",
    "DayOfWeek",
    "DayName",
    "IsWeekend",
    case
        when "DateKey" = 0 then 0
        else ("YearNumber" * 100 + "MonthNumber")::int
    end as month_key
from {{ ref('DimDate') }}
