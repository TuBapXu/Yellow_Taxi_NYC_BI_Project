-- depends_on: {{ ref('dim_date') }}
{{ config(
    materialized='incremental',
    alias='agg_zone_activity',
    incremental_strategy='append',
    pre_hook=[
        "SET LOCAL work_mem = '256MB';",
        "SET LOCAL jit = off;",
        "{{ mart_cleanup_dual_role_before_insert('month_key', is_date_key=false) }}"
    ]
) }}

-- A3: Mật độ đón / trả theo vai trò x tháng/ngày x giờ x khu vực x hãng (MR05, CB04, CB06, D1.2).
-- Gói B: giữ nguyên 3 chỉ mục trên Fact v1.3; nhánh PICKUP chạy incremental theo mart_month_keys (qua idx_fact_pickup_date),
-- nhánh DROPOFF tính đủ toàn bộ để chuyến qua tháng chính xác tuyệt đối 100%.
with pickup_agg as (
    select
        'PICKUP'::varchar(10) as role,
        d.month_key::int as month_key,
        f."PickupDateKey"::int as date_key,
        t."HourNumber"::int as hour_key,
        f."PickupZoneKey"::int as zone_key,
        f."VendorKey"::int as vendor_key,
        count(*)::bigint as trip_count
    from {{ ref('FactTaxiTrip') }} f
    join {{ ref('dim_date') }} d on d."DateKey" = f."PickupDateKey"
    join {{ ref('DimTime') }} t on t."TimeKey" = f."PickupTimeKey"
    {% if is_incremental() and var('mart_month_keys', none) is not none and (var('mart_month_keys', none) | length) > 0 %}
    where f."PickupDateKey" in (
        select "DateKey" from {{ ref('dim_date') }}
        where month_key in ({{ var('mart_month_keys') | join(', ') }})
    )
    {% endif %}
    group by 1, 2, 3, 4, 5, 6
),
dropoff_agg as (
    select
        'DROPOFF'::varchar(10) as role,
        d.month_key::int as month_key,
        f."DropoffDateKey"::int as date_key,
        t."HourNumber"::int as hour_key,
        f."DropoffZoneKey"::int as zone_key,
        f."VendorKey"::int as vendor_key,
        count(*)::bigint as trip_count
    from {{ ref('FactTaxiTrip') }} f
    join {{ ref('dim_date') }} d on d."DateKey" = f."DropoffDateKey"
    join {{ ref('DimTime') }} t on t."TimeKey" = f."DropoffTimeKey"
    group by 1, 2, 3, 4, 5, 6
)
select * from pickup_agg
union all
select * from dropoff_agg
