{{ config(
    materialized='incremental',
    alias='agg_route_monthly',
    incremental_strategy='append',
    pre_hook=[
        "SET LOCAL work_mem = '256MB';",
        "SET LOCAL jit = off;",
        "{{ mart_cleanup_before_insert('month_key') }}"
    ]
) }}

-- A6: Tổng hợp tuyến đón -> trả theo tháng/ngày x hãng (Top N CB07, D1.3).
-- Giữ thêm pickup_zone_key để dim_zone lọc trực tiếp trên Power BI (không nối dim_route ngược về dim_zone).
select
    d.month_key::int as month_key,
    f."PickupDateKey"::int as pickup_date_key,
    (f."PickupZoneKey" * 1000 + f."DropoffZoneKey")::int as route_key,
    f."PickupZoneKey"::int as pickup_zone_key,
    f."VendorKey"::int as vendor_key,
    count(*)::bigint as trip_count,
    count(*) filter (where f."IsAmountUsable")::bigint as trip_count_amount_ok,
    coalesce(sum(f."TotalAmount") filter (where f."IsAmountUsable"), 0)::numeric(18, 2) as revenue_net,
    count(*) filter (where f."IsTimeUsable" and f."IsDistanceUsable")::bigint as trip_count_td_ok,
    coalesce(sum(f."TripDistanceMiles") filter (where f."IsTimeUsable" and f."IsDistanceUsable"), 0)::numeric(22, 6) as distance_sum_td_ok,
    coalesce(sum(f."TripDurationSeconds") filter (where f."IsTimeUsable" and f."IsDistanceUsable"), 0)::numeric(22, 6) as duration_sum_td_ok
from {{ ref('FactTaxiTrip') }} f
join {{ ref('dim_date') }} d on d."DateKey" = f."PickupDateKey"
{% if is_incremental() and var('mart_month_keys', none) is not none and (var('mart_month_keys', none) | length) > 0 %}
where f."PickupDateKey" in (
    select "DateKey" from {{ ref('dim_date') }}
    where month_key in ({{ var('mart_month_keys') | join(', ') }})
)
{% endif %}
group by 1, 2, 3, 4, 5
