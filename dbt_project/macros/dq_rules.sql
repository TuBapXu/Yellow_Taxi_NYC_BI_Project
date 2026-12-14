{#
  B02 (nbinh) - Bộ rule chất lượng dữ liệu theo Data Contract v1.2 mục 2.2.
  Mỗi macro trả về một mảng text[] các mã lỗi (mảng rỗng = đạt). Mọi rule được kiểm ĐỘC LẬP,
  không dừng ở lỗi đầu tiên. Cờ usable = mảng tương ứng rỗng.
  Tham số `t` là alias của bảng/CTE chứa các cột của stg_yellow_trips.
  Tham số `r` (UP02) là alias của dòng rule theo file do macro dq_rules_by_file trả về: mọi ngưỡng, cửa sổ ngày và
  trạng thái bật/tắt (on_<mã>) lấy từ meta.dq_rule_config, không ghi số cứng ở đây.
#}

{# --- Thời gian: is_time_usable ----------------------------------------------------------- #}
{% macro dq_time_codes(t, r) -%}
    array_remove(array[
        -- Thiếu một trong hai mốc thời gian
        case when {{ r }}.on_missing_time
                  and ({{ t }}.pickup_datetime is null or {{ t }}.dropoff_datetime is null)
             then 'MISSING_TIME' end,
        -- Ngày đón hoặc trả nằm ngoài cửa sổ của tháng file (bao gồm hai biên). Timestamp NULL không bị gắn mã này
        case when {{ r }}.on_date_out_of_domain
                  and ({{ t }}.pickup_datetime::date not between {{ r }}.domain_start and {{ r }}.domain_end
                       or {{ t }}.dropoff_datetime::date not between {{ r }}.domain_start and {{ r }}.domain_end)
             then 'DATE_OUT_OF_DOMAIN' end,
        -- Trả khách không sau đón khách (bao gồm bằng nhau)
        case when {{ r }}.on_time_reversed and {{ t }}.dropoff_datetime <= {{ t }}.pickup_datetime
             then 'TIME_REVERSED' end,
        -- Thời lượng vượt ngưỡng (v1.2: 24 giờ)
        case when {{ r }}.on_duration_over_24h and {{ t }}.trip_duration_seconds > {{ r }}.max_duration_seconds
             then 'DURATION_OVER_24H' end
    ]::text[], null)
{%- endmacro %}

{# --- Quãng đường: is_distance_usable (0 < d <= max_miles) ---------------------------------- #}
{% macro dq_distance_codes(t, r) -%}
    array_remove(array[
        case when {{ r }}.on_missing_distance  and {{ t }}.trip_distance is null then 'MISSING_DISTANCE'
             when {{ r }}.on_negative_distance and {{ t }}.trip_distance < 0     then 'NEGATIVE_DISTANCE'
             when {{ r }}.on_zero_distance     and {{ t }}.trip_distance = 0     then 'ZERO_DISTANCE'
             when {{ r }}.on_distance_outlier  and {{ t }}.trip_distance > {{ r }}.max_distance_miles then 'DISTANCE_OUTLIER'
        end
    ]::text[], null)
{%- endmacro %}

{# --- Tiền: is_amount_usable (3 điều kiện) ------------------------------------------------- #}
{% macro dq_amount_codes(t, r) -%}
    array_remove(array[
        -- Điều kiện 1: đủ dữ liệu và không âm
        case when {{ r }}.on_missing_total_amount and {{ t }}.total_amount is null then 'MISSING_TOTAL_AMOUNT' end,
        case when {{ r }}.on_missing_fare_amount and {{ t }}.fare_amount  is null then 'MISSING_FARE_AMOUNT'  end,
        case when {{ r }}.on_missing_tip_amount and {{ t }}.tip_amount   is null then 'MISSING_TIP_AMOUNT'   end,
        case when {{ r }}.on_negative_total_amount and {{ t }}.total_amount < 0  then 'NEGATIVE_TOTAL_AMOUNT'
             when {{ r }}.on_zero_total_amount and {{ t }}.total_amount = 0  then 'ZERO_TOTAL_AMOUNT' end,
        case when {{ r }}.on_negative_fare and {{ t }}.fare_amount  < 0  then 'NEGATIVE_FARE' end,
        case when {{ r }}.on_negative_tip and {{ t }}.tip_amount   < 0  then 'NEGATIVE_TIP'  end,
        -- Điều kiện 2: chặn cực trị
        case when {{ r }}.on_amount_over_5000 and {{ t }}.total_amount > {{ r }}.max_total_usd then 'AMOUNT_OVER_5000' end,
        -- Điều kiện 3: cấu thành cước hợp lý (sai số theo cấu hình, v1.2: 1 cent; tolls thiếu tính là 0 chỉ trong phép kiểm)
        case when {{ r }}.on_inconsistent_total
                  and {{ t }}.total_amount + {{ r }}.total_tolerance_usd
                      < {{ t }}.fare_amount + {{ t }}.tip_amount + coalesce({{ t }}.tolls_amount, 0)
             then 'INCONSISTENT_TOTAL' end
    ]::text[], null)
{%- endmacro %}

{# --- Thuộc tính: attribute_quality_flags (không ảnh hưởng 3 cờ usable) ------------------ #}
{# vendor_is_mapped / rate_code_is_mapped: boolean, tính từ seed mapping dùng chung với S02 #}
{% macro dq_attribute_codes(t, r, vendor_is_mapped, rate_code_is_mapped) -%}
    array_remove(array[
        case when {{ r }}.on_missing_passenger_count and {{ t }}.passenger_count is null then 'MISSING_PASSENGER_COUNT'
             when {{ r }}.on_invalid_passenger_count
                  and ({{ t }}.passenger_count < {{ r }}.min_passenger_count
                       or {{ t }}.passenger_count > {{ r }}.max_passenger_count) then 'INVALID_PASSENGER_COUNT'
        end,
        case when {{ r }}.on_missing_vendor and {{ t }}.vendor_id is null then 'MISSING_VENDOR'
             when {{ r }}.on_unmapped_vendor and {{ t }}.vendor_id is not null and not {{ vendor_is_mapped }} then 'UNMAPPED_VENDOR'
        end,
        case when {{ r }}.on_missing_rate_code and {{ t }}.rate_code_id is null then 'MISSING_RATE_CODE'
             when {{ r }}.on_unmapped_rate_code and {{ t }}.rate_code_id is not null and not {{ rate_code_is_mapped }} then 'UNMAPPED_RATE_CODE'
        end,
        -- store flag: NULL nguồn -> MISSING; có giá trị gốc nhưng ngoài danh sách cho phép (v1.2: Y, N) -> INVALID
        case when {{ r }}.on_missing_store_and_fwd_flag and {{ t }}.store_and_fwd_flag_raw is null
                  then 'MISSING_STORE_AND_FWD_FLAG'
             when {{ r }}.on_invalid_store_and_fwd_flag
                  and not jsonb_exists({{ r }}.allowed_store_flags, upper({{ t }}.store_and_fwd_flag_raw))
                  then 'INVALID_STORE_AND_FWD_FLAG'
        end,
        -- Tiền nguồn có hơn 2 chữ số thập phân, đã làm tròn về cent ở B01
        case when {{ r }}.on_money_rounded and {{ t }}.money_rounded_columns is not null then 'MONEY_ROUNDED' end
    ]::text[], null)
{%- endmacro %}

{# --- Gộp mã: không lặp, sắp alphabet, nối ';'; không có mã -> NULL ------------------------ #}
{% macro dq_join_codes(codes_expr) -%}
    {#- RFC-002 v2, điều kiện 4: mảng rỗng (đa số dòng sạch) trả NULL ngay, bỏ qua subquery unnest/string_agg.
        Kết quả không đổi vì string_agg trên tập rỗng vốn đã trả NULL. -#}
    case when cardinality({{ codes_expr }}) = 0 then null
         else (select string_agg(distinct c, ';' order by c) from unnest({{ codes_expr }}) as c)
    end
{%- endmacro %}
