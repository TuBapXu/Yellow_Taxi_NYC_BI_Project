{{ config(
    materialized='incremental',
    alias='agg_payment_monthly',
    incremental_strategy='append',
    pre_hook=[
        "SET LOCAL work_mem = '256MB';",
        "SET LOCAL jit = off;",
        "{{ mart_cleanup_before_insert('month_key') }}"
    ]
) }}

-- A7: Bảng phương thức thanh toán tách riêng khỏi A1 (phục vụ CB03 visual 4.1 & Donut D1.4).
-- Grain: tháng/ngày đón x khu vực đón x hãng x phương thức thanh toán.
select
    d.month_key::int as month_key,
    f."PickupDateKey"::int as pickup_date_key,
    f."PickupZoneKey"::int as pickup_zone_key,
    f."VendorKey"::int as vendor_key,
    f."PaymentTypeKey"::int as payment_type_key,
    count(*)::bigint as trip_count,
    count(*) filter (where f."IsAmountUsable")::bigint as trip_count_amount_ok,
    coalesce(sum(f."TotalAmount") filter (where f."IsAmountUsable"), 0)::numeric(18, 2) as revenue_net
from {{ ref('FactTaxiTrip') }} f
join {{ ref('dim_date') }} d on d."DateKey" = f."PickupDateKey"
{% if is_incremental() and var('mart_month_keys', none) is not none and (var('mart_month_keys', none) | length) > 0 %}
where f."PickupDateKey" in (
    select "DateKey" from {{ ref('dim_date') }}
    where month_key in ({{ var('mart_month_keys') | join(', ') }})
)
{% endif %}
group by 1, 2, 3, 4, 5
