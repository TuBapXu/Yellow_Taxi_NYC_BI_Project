{{ config(
    materialized='incremental',
    alias='agg_trip_hourly',
    incremental_strategy='append',
    pre_hook=[
        "SET LOCAL work_mem = '256MB';",
        "SET LOCAL jit = off;",
        "{{ mart_cleanup_before_insert('month_key') }}"
    ]
) }}

-- A2: Tổng hợp theo tháng/ngày đón x giờ đón x khu vực đón x hãng (phục vụ MR05B_GIO, CB02 giao điểm ngày x giờ)
select
    d.month_key::int as month_key,
    f."PickupDateKey"::int as pickup_date_key,
    t."HourNumber"::int as pickup_hour_key,
    f."PickupZoneKey"::int as pickup_zone_key,
    f."VendorKey"::int as vendor_key,
    count(*)::bigint as trip_count,
    count(*) filter (where f."IsAmountUsable")::bigint as trip_count_amount_ok,
    coalesce(sum(f."TotalAmount") filter (where f."IsAmountUsable"), 0)::numeric(18, 2) as revenue_net
from {{ ref('FactTaxiTrip') }} f
join {{ ref('dim_date') }} d on d."DateKey" = f."PickupDateKey"
join {{ ref('DimTime') }} t on t."TimeKey" = f."PickupTimeKey"
{% if is_incremental() and var('mart_month_keys', none) is not none and (var('mart_month_keys', none) | length) > 0 %}
where f."PickupDateKey" in (
    select "DateKey" from {{ ref('dim_date') }}
    where month_key in ({{ var('mart_month_keys') | join(', ') }})
)
{% endif %}
group by 1, 2, 3, 4, 5
