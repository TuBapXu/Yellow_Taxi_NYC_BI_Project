{{ config(tags=['bi_mart']) }}
-- Đối soát tổng chuyến trên toàn bộ 7 bảng mart A1..A7 với dds."FactTaxiTrip".
-- Khi chạy Incremental (có mart_month_keys): đối soát A1 vs Fact trên đúng tháng mới (qua idx_fact_pickup_date)
-- và đối soát chéo toàn bộ lịch sử giữa A1 với A2..A7 (kể cả chiều PICKUP & DROPOFF của A3, A4) ngay trên tầng Mart.
{% set mks = var('mart_month_keys', none) %}
{% set scoped = (mks is not none and (mks | length) > 0) %}
{% if scoped %}
with fact_scoped as (
    select count(*)::bigint as fact_trips
    from {{ ref('FactTaxiTrip') }}
    where "PickupDateKey" in (
        select "DateKey" from {{ ref('dim_date') }}
        where month_key in ({{ mks | join(', ') }})
    )
),
a1_scoped as (
    select coalesce(sum(trip_count), 0)::bigint as a1_trips
    from {{ ref('agg_trip_daily') }}
    where pickup_date_key in (
        select "DateKey" from {{ ref('dim_date') }}
        where month_key in ({{ mks | join(', ') }})
    )
),
a1_full as (
    select coalesce(sum(trip_count), 0)::bigint as a1_all_trips
    from {{ ref('agg_trip_daily') }}
),
checks as (
    select 'A1_scoped_vs_Fact' as mart_table, (select a1_trips from a1_scoped) as mart_trips, (select fact_trips from fact_scoped) as ref_trips
    union all
    select 'A2_full_vs_A1', coalesce(sum(trip_count), 0)::bigint, (select a1_all_trips from a1_full) from {{ ref('agg_trip_hourly') }}
    union all
    select 'A3_PICKUP_full_vs_A1', coalesce(sum(trip_count), 0)::bigint, (select a1_all_trips from a1_full) from {{ ref('agg_zone_activity') }} where role = 'PICKUP'
    union all
    select 'A3_DROPOFF_full_vs_A1', coalesce(sum(trip_count), 0)::bigint, (select a1_all_trips from a1_full) from {{ ref('agg_zone_activity') }} where role = 'DROPOFF'
    union all
    select 'A4_PICKUP_full_vs_A1', coalesce(sum(trip_count), 0)::bigint, (select a1_all_trips from a1_full) from {{ ref('agg_rhythm') }} where role = 'PICKUP'
    union all
    select 'A4_DROPOFF_full_vs_A1', coalesce(sum(trip_count), 0)::bigint, (select a1_all_trips from a1_full) from {{ ref('agg_rhythm') }} where role = 'DROPOFF'
    union all
    select 'A5_full_vs_A1', coalesce(sum(trip_count), 0)::bigint, (select a1_all_trips from a1_full) from {{ ref('agg_trip_profile') }}
    union all
    select 'A6_full_vs_A1', coalesce(sum(trip_count), 0)::bigint, (select a1_all_trips from a1_full) from {{ ref('agg_route_monthly') }}
    union all
    select 'A7_full_vs_A1', coalesce(sum(trip_count), 0)::bigint, (select a1_all_trips from a1_full) from {{ ref('agg_payment_monthly') }}
)
select mart_table, mart_trips, ref_trips as fact_trips, (mart_trips - ref_trips) as diff
from checks
where mart_trips <> ref_trips
{% else %}
with fact_total as (
    select count("SourceFileID")::bigint as fact_trips from {{ ref('FactTaxiTrip') }}
),
checks as (
    select 'A1_agg_trip_daily' as mart_table, coalesce(sum(trip_count), 0)::bigint as mart_trips from {{ ref('agg_trip_daily') }}
    union all
    select 'A2_agg_trip_hourly', coalesce(sum(trip_count), 0)::bigint from {{ ref('agg_trip_hourly') }}
    union all
    select 'A3_agg_zone_activity_PICKUP', coalesce(sum(trip_count), 0)::bigint from {{ ref('agg_zone_activity') }} where role = 'PICKUP'
    union all
    select 'A3_agg_zone_activity_DROPOFF', coalesce(sum(trip_count), 0)::bigint from {{ ref('agg_zone_activity') }} where role = 'DROPOFF'
    union all
    select 'A4_agg_rhythm_PICKUP', coalesce(sum(trip_count), 0)::bigint from {{ ref('agg_rhythm') }} where role = 'PICKUP'
    union all
    select 'A4_agg_rhythm_DROPOFF', coalesce(sum(trip_count), 0)::bigint from {{ ref('agg_rhythm') }} where role = 'DROPOFF'
    union all
    select 'A5_agg_trip_profile', coalesce(sum(trip_count), 0)::bigint from {{ ref('agg_trip_profile') }}
    union all
    select 'A6_agg_route_monthly', coalesce(sum(trip_count), 0)::bigint from {{ ref('agg_route_monthly') }}
    union all
    select 'A7_agg_payment_monthly', coalesce(sum(trip_count), 0)::bigint from {{ ref('agg_payment_monthly') }}
)
select c.mart_table, c.mart_trips, f.fact_trips, (c.mart_trips - f.fact_trips) as diff
from checks c
cross join fact_total f
where c.mart_trips <> f.fact_trips
{% endif %}
