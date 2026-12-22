-- depends_on: {{ ref('dim_date') }}
{{ config(
    materialized='incremental',
    alias='agg_rhythm',
    incremental_strategy='append',
    pre_hook=[
        "SET LOCAL work_mem = '256MB';",
        "SET LOCAL jit = off;",
        "{{ mart_cleanup_dual_role_before_insert('date_key', is_date_key=true) }}"
    ]
) }}

-- A4: Nhịp độ hoạt động theo vai trò x ngày x giờ (heatmap CB04 thứ x giờ).
-- Gói B: giữ nguyên 3 chỉ mục trên Fact v1.3; nhánh PICKUP chạy incremental theo mart_month_keys (qua idx_fact_pickup_date),
-- nhánh DROPOFF tính đủ toàn bộ để chuyến qua ngày/tháng chính xác tuyệt đối 100%.
with pickup_agg as (
    select
        'PICKUP'::varchar(10) as role,
        f."PickupDateKey"::int as date_key,
        t."HourNumber"::int as hour_key,
        count(*)::bigint as trip_count
    from {{ ref('FactTaxiTrip') }} f
    join {{ ref('DimTime') }} t on t."TimeKey" = f."PickupTimeKey"
    {% if is_incremental() and var('mart_month_keys', none) is not none and (var('mart_month_keys', none) | length) > 0 %}
    where f."PickupDateKey" in (
        select "DateKey" from {{ ref('dim_date') }}
        where month_key in ({{ var('mart_month_keys') | join(', ') }})
    )
    {% endif %}
    group by 1, 2, 3
),
dropoff_agg as (
    select
        'DROPOFF'::varchar(10) as role,
        f."DropoffDateKey"::int as date_key,
        t."HourNumber"::int as hour_key,
        count(*)::bigint as trip_count
    from {{ ref('FactTaxiTrip') }} f
    join {{ ref('DimTime') }} t on t."TimeKey" = f."DropoffTimeKey"
    group by 1, 2, 3
)
select * from pickup_agg
union all
select * from dropoff_agg
