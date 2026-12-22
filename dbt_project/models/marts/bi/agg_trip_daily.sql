-- depends_on: {{ ref('dim_date') }}
{{ config(
    materialized='incremental',
    alias='agg_trip_daily',
    incremental_strategy='append',
    pre_hook=[
        "SET LOCAL work_mem = '256MB';",
        "SET LOCAL jit = off;",
        "{{ mart_cleanup_before_insert('pickup_date_key', is_date_key=true) }}"
    ]
) }}

-- A1: Bảng tổng hợp theo ngày đón x khu vực đón x hãng (đã tách payment_type_key sang A7 agg_payment_monthly).
-- Chỉ lưu số đếm và phép cộng để Power BI tính bằng DIVIDE(SUM, SUM).
with scoped_fact as (
    select f.*
    from {{ ref('FactTaxiTrip') }} f
    {% if is_incremental() and var('mart_month_keys', none) is not none and (var('mart_month_keys', none) | length) > 0 %}
    where f."PickupDateKey" in (
        select "DateKey" from {{ ref('dim_date') }}
        where month_key in ({{ var('mart_month_keys') | join(', ') }})
    )
    {% endif %}
)
select
    f."PickupDateKey"::int as pickup_date_key,
    f."PickupZoneKey"::int as pickup_zone_key,
    f."VendorKey"::int as vendor_key,

    -- Số chuyến & hành khách
    count(*)::bigint as trip_count,
    coalesce(sum(f."PassengerCount"), 0)::bigint as passenger_sum,
    count(*) filter (where f."PassengerCount" is null)::bigint as trip_count_passenger_null,
    coalesce(sum(f."PassengerCount") filter (where f."PassengerGroupKey" <> 0), 0)::bigint as passenger_sum_valid,
    count(*) filter (where f."PassengerGroupKey" <> 0)::bigint as trip_count_passenger_valid,

    -- Doanh thu gộp & thuần
    coalesce(sum(f."TotalAmount"), 0)::numeric(18, 2) as revenue_gross,
    count(*) filter (where f."IsAmountUsable")::bigint as trip_count_amount_ok,
    coalesce(sum(f."TotalAmount") filter (where f."IsAmountUsable"), 0)::numeric(18, 2) as revenue_net,

    -- 8 thành phần doanh thu thuần (MR02, MR03)
    coalesce(sum(coalesce(f."FareAmount", 0)) filter (where f."IsAmountUsable"), 0)::numeric(18, 2) as fare_net,
    coalesce(sum(coalesce(f."Extra", 0)) filter (where f."IsAmountUsable"), 0)::numeric(18, 2) as extra_net,
    coalesce(sum(coalesce(f."MtaTax", 0)) filter (where f."IsAmountUsable"), 0)::numeric(18, 2) as mta_tax_net,
    coalesce(sum(coalesce(f."ImprovementSurcharge", 0)) filter (where f."IsAmountUsable"), 0)::numeric(18, 2) as improvement_net,
    coalesce(sum(coalesce(f."CongestionSurcharge", 0)) filter (where f."IsAmountUsable"), 0)::numeric(18, 2) as congestion_net,
    coalesce(sum(coalesce(f."AirportFee", 0)) filter (where f."IsAmountUsable"), 0)::numeric(18, 2) as airport_net,
    coalesce(sum(coalesce(f."TollsAmount", 0)) filter (where f."IsAmountUsable"), 0)::numeric(18, 2) as tolls_net,
    coalesce(sum(coalesce(f."TipAmount", 0)) filter (where f."IsAmountUsable"), 0)::numeric(18, 2) as tip_net,

    -- Cự ly, thời lượng & tốc độ (theo đúng bộ lọc từng KPI)
    count(*) filter (where f."IsDistanceUsable")::bigint as trip_count_dist_ok,
    coalesce(sum(f."TripDistanceMiles") filter (where f."IsDistanceUsable"), 0)::numeric(22, 6) as distance_sum_dist_ok,
    count(*) filter (where f."IsTimeUsable")::bigint as trip_count_time_ok,
    coalesce(sum(f."TripDurationSeconds") filter (where f."IsTimeUsable"), 0)::numeric(22, 6) as duration_sum_time_ok,
    count(*) filter (where f."IsTimeUsable" and f."IsDistanceUsable")::bigint as trip_count_td_ok,
    coalesce(sum(f."TripDistanceMiles") filter (where f."IsTimeUsable" and f."IsDistanceUsable"), 0)::numeric(22, 6) as distance_sum_td_ok,
    coalesce(sum(f."TripDurationSeconds") filter (where f."IsTimeUsable" and f."IsDistanceUsable"), 0)::numeric(22, 6) as duration_sum_td_ok,
    coalesce(sum(f."FareAmount") filter (where f."IsAmountUsable" and f."IsDistanceUsable"), 0)::numeric(18, 2) as fare_sum_amt_dist_ok,
    coalesce(sum(f."TripDistanceMiles") filter (where f."IsAmountUsable" and f."IsDistanceUsable"), 0)::numeric(22, 6) as distance_sum_amt_dist_ok,

    -- Tip rate chuẩn B03 MR01 (thẻ tín dụng + FareAmount > 0 + IsAmountUsable)
    count(*) filter (where p."IsElectronicTipObservable" and f."FareAmount" > 0 and f."IsAmountUsable")::bigint as trip_count_tip_base,
    coalesce(sum(f."TipAmount") filter (where p."IsElectronicTipObservable" and f."FareAmount" > 0 and f."IsAmountUsable"), 0)::numeric(18, 2) as tip_sum_tip_base,
    coalesce(sum(f."FareAmount") filter (where p."IsElectronicTipObservable" and f."FareAmount" > 0 and f."IsAmountUsable"), 0)::numeric(18, 2) as fare_sum_tip_base,

    -- Chất lượng dữ liệu
    count(*) filter (where not (f."IsTimeUsable" and f."IsDistanceUsable" and f."IsAmountUsable"))::bigint as trip_count_dq_issue
from scoped_fact f
join {{ ref('DimPaymentType') }} p on p."PaymentTypeKey" = f."PaymentTypeKey"
group by 1, 2, 3
