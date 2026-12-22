{{ config(
    materialized='incremental',
    alias='agg_trip_profile',
    incremental_strategy='append',
    pre_hook=[
        "SET LOCAL work_mem = '256MB';",
        "SET LOCAL jit = off;",
        "{{ mart_cleanup_before_insert('month_key') }}"
    ]
) }}

-- A5: Hồ sơ hành vi chuyến (tháng x biểu phí x nhóm khách x dải cự ly x thanh toán — CB05, MR01)
select
    d.month_key::int as month_key,
    f."RateCodeKey"::int as rate_code_key,
    f."PassengerGroupKey"::int as passenger_group_key,
    f."DistanceBandKey"::int as distance_band_key,
    f."PaymentTypeKey"::int as payment_type_key,
    count(*)::bigint as trip_count,
    coalesce(sum(f."PassengerCount"), 0)::bigint as passenger_sum,
    count(*) filter (where f."PassengerCount" is null)::bigint as trip_count_passenger_null,
    coalesce(sum(f."PassengerCount") filter (where f."PassengerGroupKey" <> 0), 0)::bigint as passenger_sum_valid,
    count(*) filter (where f."PassengerGroupKey" <> 0)::bigint as trip_count_passenger_valid,
    count(*) filter (where f."IsAmountUsable")::bigint as trip_count_amount_ok,
    coalesce(sum(f."TotalAmount") filter (where f."IsAmountUsable"), 0)::numeric(18, 2) as revenue_net,
    count(*) filter (where f."IsDistanceUsable")::bigint as trip_count_dist_ok,
    coalesce(sum(f."TripDistanceMiles") filter (where f."IsDistanceUsable"), 0)::numeric(22, 6) as distance_sum_dist_ok,
    count(*) filter (where f."IsTimeUsable" and f."IsDistanceUsable")::bigint as trip_count_td_ok,
    coalesce(sum(f."TripDistanceMiles") filter (where f."IsTimeUsable" and f."IsDistanceUsable"), 0)::numeric(22, 6) as distance_sum_td_ok,
    coalesce(sum(f."TripDurationSeconds") filter (where f."IsTimeUsable" and f."IsDistanceUsable"), 0)::numeric(22, 6) as duration_sum_td_ok,
    count(*) filter (where p."IsElectronicTipObservable" and f."FareAmount" > 0 and f."IsAmountUsable")::bigint as trip_count_tip_base,
    coalesce(sum(f."TipAmount") filter (where p."IsElectronicTipObservable" and f."FareAmount" > 0 and f."IsAmountUsable"), 0)::numeric(18, 2) as tip_sum_tip_base,
    coalesce(sum(f."FareAmount") filter (where p."IsElectronicTipObservable" and f."FareAmount" > 0 and f."IsAmountUsable"), 0)::numeric(18, 2) as fare_sum_tip_base
from {{ ref('FactTaxiTrip') }} f
join {{ ref('dim_date') }} d on d."DateKey" = f."PickupDateKey"
join {{ ref('DimPaymentType') }} p on p."PaymentTypeKey" = f."PaymentTypeKey"
{% if is_incremental() and var('mart_month_keys', none) is not none and (var('mart_month_keys', none) | length) > 0 %}
where f."PickupDateKey" in (
    select "DateKey" from {{ ref('dim_date') }}
    where month_key in ({{ var('mart_month_keys') | join(', ') }})
)
{% endif %}
group by 1, 2, 3, 4, 5
