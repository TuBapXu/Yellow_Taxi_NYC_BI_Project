-- B02 + UP02 (nbinh): cửa sổ DATE_OUT_OF_DOMAIN phụ thuộc THÁNG CỦA FILE, không phụ thuộc phạm vi lịch DimDate.
-- Không đọc staging nên chạy được cả với dữ liệu thật lẫn mock. Trả về dòng vi phạm, 0 dòng = PASS.
-- Kỳ vọng bên dưới ứng với cấu hình v1.2; đổi cửa sổ trong meta.dq_rule_config thì phải cập nhật test này.
with probe as (
    select check_name, source_file_name, pickup_datetime, dropoff_datetime, expect_out_of_domain,
           extract(epoch from dropoff_datetime - pickup_datetime) as trip_duration_seconds
    from (values
        -- DimDate có ngày 2028 nhưng file 2023 vẫn phải bị gắn cờ
        ('trip_2028_in_2023_file', 'yellow_tripdata_2023-06.parquet', timestamp '2028-06-15 10:00', timestamp '2028-06-15 10:20', true),
        ('trip_2022_in_domain',    'yellow_tripdata_2022-03.parquet', timestamp '2022-03-15 10:00', timestamp '2022-03-15 10:20', false),
        -- File lịch sử: 31/12/2020 đến hết 01/01/2024
        ('hist_lower_edge',        'yellow_tripdata_2021-01.parquet', timestamp '2020-12-31 00:00', timestamp '2020-12-31 00:10', false),
        ('hist_below_lower',       'yellow_tripdata_2021-01.parquet', timestamp '2020-12-30 23:50', timestamp '2020-12-31 00:10', true),
        ('hist_upper_edge',        'yellow_tripdata_2023-12.parquet', timestamp '2024-01-01 23:40', timestamp '2024-01-01 23:59', false),
        ('hist_above_upper',       'yellow_tripdata_2023-12.parquet', timestamp '2024-01-01 23:50', timestamp '2024-01-02 00:05', true),
        -- File 01/2024: 31/12/2023 đến hết 01/02/2024 (trước UP02 cả tháng này bị cờ giả)
        ('m2024_01_normal',        'yellow_tripdata_2024-01.parquet', timestamp '2024-01-15 10:00', timestamp '2024-01-15 10:20', false),
        ('m2024_01_lower_edge',    'yellow_tripdata_2024-01.parquet', timestamp '2023-12-31 23:50', timestamp '2024-01-01 00:10', false),
        ('m2024_01_below_lower',   'yellow_tripdata_2024-01.parquet', timestamp '2023-12-30 23:50', timestamp '2023-12-31 00:10', true),
        ('m2024_01_upper_edge',    'yellow_tripdata_2024-01.parquet', timestamp '2024-01-31 23:50', timestamp '2024-02-01 23:59', false),
        ('m2024_01_above_upper',   'yellow_tripdata_2024-01.parquet', timestamp '2024-01-31 23:50', timestamp '2024-02-02 00:00', true),
        ('m2024_01_year_2009',     'yellow_tripdata_2024-01.parquet', timestamp '2009-01-01 00:10', timestamp '2009-01-01 00:20', true),
        -- Tháng 2 năm nhuận: cửa sổ trượt theo tháng kế tiếp
        ('m2024_02_leap_day',      'yellow_tripdata_2024-02.parquet', timestamp '2024-02-29 10:00', timestamp '2024-03-01 10:00', false),
        ('m2024_02_above_upper',   'yellow_tripdata_2024-02.parquet', timestamp '2024-03-02 10:00', timestamp '2024-03-02 10:20', true),
        -- Thiếu cả hai mốc: thuộc MISSING_TIME, không phải DATE_OUT_OF_DOMAIN
        ('both_times_null',        'yellow_tripdata_2024-01.parquet', null::timestamp, null::timestamp, false)
    ) v(check_name, source_file_name, pickup_datetime, dropoff_datetime, expect_out_of_domain)
),

dq as (
    {{ dq_rules_by_file('select distinct source_file_name from probe') }}
)

select p.check_name, 'DQ_FLAG_MISMATCH' as problem
from probe p
left join dq on dq.source_file_name = p.source_file_name
where ('DATE_OUT_OF_DOMAIN' = any({{ dq_time_codes('p', 'dq') }})) is distinct from p.expect_out_of_domain

union all
-- DimDate phải phủ đến dim_date_end (để các tháng 2024+ có DateKey thật, không rơi về Key 0)
select 'dimdate_covers_dim_date_end', 'DIMDATE_MISSING_END_DATE'
where not exists (
    select 1 from {{ ref('DimDate') }} where "FullDate" = date '{{ var("dim_date_end") }}'
)
