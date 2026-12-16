{#
  UP02 (nbinh) - Đọc rule DQ từ meta.dq_rule_config (hợp đồng UP01) lúc TRUY VẤN, không ghi cứng trong dbt.

  dq_rules_by_file(files_sql): mỗi file nguồn trả đúng 1 dòng gồm
    - rule_version, domain_start, domain_end : cùng kết quả với hàm meta.dq_date_window(tháng file)
    - ngưỡng lấy từ params                   : max_duration_seconds, max_distance_miles, max_total_usd, ...
    - on_<mã rule>                           : rule có đang bật cho tháng đó hay không

  VÌ SAO KHÔNG GỌI THẲNG meta.dq_date_window TRONG VIEW: hàm đó là PL/pgSQL có khối EXCEPTION nên phải để
  PARALLEL UNSAFE (PostgreSQL 16 cấm subtransaction khi đang chạy song song). Chỉ cần xuất hiện một lần, cả truy vấn
  nạp Fact mất parallel scan. Vì vậy cửa sổ được tính bằng SQL thuần từ cùng params; test
  assert_dq_window_matches_meta so từng tháng với hàm gốc để hai cách tính không thể lệch nhau.
#}

{# 26 mã rule của hợp đồng UP01, theo nhóm #}
{% macro dq_rule_catalog() %}
    {{ return({
        'time': ['MISSING_TIME', 'DATE_OUT_OF_DOMAIN', 'TIME_REVERSED', 'DURATION_OVER_24H'],
        'distance': ['MISSING_DISTANCE', 'NEGATIVE_DISTANCE', 'ZERO_DISTANCE', 'DISTANCE_OUTLIER'],
        'amount': ['MISSING_TOTAL_AMOUNT', 'MISSING_FARE_AMOUNT', 'MISSING_TIP_AMOUNT',
                   'NEGATIVE_TOTAL_AMOUNT', 'ZERO_TOTAL_AMOUNT', 'NEGATIVE_FARE', 'NEGATIVE_TIP',
                   'AMOUNT_OVER_5000', 'INCONSISTENT_TOTAL'],
        'attribute': ['MISSING_PASSENGER_COUNT', 'INVALID_PASSENGER_COUNT', 'MISSING_VENDOR', 'UNMAPPED_VENDOR',
                      'MISSING_RATE_CODE', 'UNMAPPED_RATE_CODE', 'MISSING_STORE_AND_FWD_FLAG',
                      'INVALID_STORE_AND_FWD_FLAG', 'MONEY_ROUNDED']
    }) }}
{% endmacro %}

{#
  Tháng của file lấy từ TÊN file (không lấy từ ngày chuyến đi, vì ngày chuyến đi chính là thứ đang được kiểm).
  Tên không đúng mẫu thì truy vấn báo lỗi ngay (ép chuỗi mô tả sang date), không âm thầm dùng cửa sổ mặc định.
  Seed giả lập không có tháng trong tên: dùng var dq_mock_file_month, chỉ khi b01_use_mock=true.
#}
{% macro dq_file_month(file_name) -%}
    case
        when {{ file_name }} ~ '^yellow_tripdata_[0-9]{4}-(0[1-9]|1[0-2])[.]parquet$'
            then (substring({{ file_name }} from 17 for 7) || '-01')::date
        {%- if var('b01_use_mock', false) %}
        when {{ file_name }} like 'mock%' then date '{{ var("dq_mock_file_month") }}'
        {%- endif %}
        else ('DQ: ten file khong xac dinh duoc thang: ' || {{ file_name }})::date
    end
{%- endmacro %}

{# files_sql: câu SELECT trả 1 cột tên file, mỗi file 1 dòng #}
{% macro dq_rules_by_file(files_sql) -%}
    select
        fm.source_file_name,
        fm.file_month,
        c.rule_version,
        -- Không có cấu hình cho tháng này thì dừng với lỗi rõ ràng, giống meta.dq_date_window
        case when c.date_params is null
                 then ('DQ: khong co cau hinh DATE_OUT_OF_DOMAIN dang bat cho thang ' || fm.file_month)::date
             when fm.file_month < (c.date_params ->> 'switch_month')::date
                 then (c.date_params ->> 'historical_start')::date
             else fm.file_month - (c.date_params ->> 'days_before')::integer
        end                                                         as domain_start,
        case when fm.file_month < (c.date_params ->> 'switch_month')::date
                 then (c.date_params ->> 'historical_end')::date
             else (fm.file_month + interval '1 month')::date - 1 + (c.date_params ->> 'days_after')::integer
        end                                                         as domain_end,
        c.max_duration_seconds,
        c.max_distance_miles,
        c.max_total_usd,
        c.total_tolerance_usd,
        c.min_passenger_count,
        c.max_passenger_count,
        c.allowed_store_flags
        {%- for codes in dq_rule_catalog().values() %}{% for code in codes %},
        c.on_{{ code | lower }}
        {%- endfor %}{% endfor %}
    from (
        select f.source_file_name, {{ dq_file_month('f.source_file_name') }} as file_month
        from ({{ files_sql }}) f(source_file_name)
    ) fm
    -- Ràng buộc ex_dq_active_period (UP01) bảo đảm mỗi mã có tối đa 1 cấu hình bật cho một tháng
    cross join lateral (
        select
            max(d.rule_version) filter (where d.rule_code = 'DATE_OUT_OF_DOMAIN')                            as rule_version,
            (max(d.params::text) filter (where d.rule_code = 'DATE_OUT_OF_DOMAIN'))::jsonb                   as date_params,
            max((d.params ->> 'max_seconds')::numeric)   filter (where d.rule_code = 'DURATION_OVER_24H')    as max_duration_seconds,
            max((d.params ->> 'max_miles')::numeric)     filter (where d.rule_code = 'DISTANCE_OUTLIER')     as max_distance_miles,
            max((d.params ->> 'max_usd')::numeric)       filter (where d.rule_code = 'AMOUNT_OVER_5000')     as max_total_usd,
            max((d.params ->> 'tolerance_usd')::numeric) filter (where d.rule_code = 'INCONSISTENT_TOTAL')   as total_tolerance_usd,
            max((d.params ->> 'min_count')::integer)     filter (where d.rule_code = 'INVALID_PASSENGER_COUNT') as min_passenger_count,
            max((d.params ->> 'max_count')::integer)     filter (where d.rule_code = 'INVALID_PASSENGER_COUNT') as max_passenger_count,
            (max((d.params -> 'allowed')::text) filter (where d.rule_code = 'INVALID_STORE_AND_FWD_FLAG'))::jsonb as allowed_store_flags
            {%- for codes in dq_rule_catalog().values() %}{% for code in codes %},
            coalesce(bool_or(d.rule_code = '{{ code }}'), false) as on_{{ code | lower }}
            {%- endfor %}{% endfor %}
        from {{ source('meta', 'dq_rule_config') }} d
        where d.is_active
          and daterange(d.effective_from, d.effective_to, '[)') @> fm.file_month
    ) c
    -- Giữ offset 0: buộc PostgreSQL tính ngưỡng một lần cho mỗi file. Bỏ đi thì planner gộp subquery này vào truy vấn
    -- ngoài và đọc lại JSON + ép ngày cho TỪNG DÒNG (đo trên 1,37 triệu dòng: 12,8s thành 31,5s).
    offset 0
{%- endmacro %}
