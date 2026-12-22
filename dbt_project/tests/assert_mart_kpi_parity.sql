{{ config(tags=['bi_mart']) }}
-- Đối soát 10/10 KPI tính từ mart.agg_trip_daily (A1) so với tính trực tiếp trên dds."FactTaxiTrip".
-- Khi chạy Incremental (có mart_month_keys): lọc đúng các tháng vừa cập nhật qua idx_fact_pickup_date (~15s).
-- Khi chạy Full Load (không có mart_month_keys): đối soát 100% toàn bảng Fact.
{% set mks = var('mart_month_keys', none) %}
{% set scoped = (mks is not none and (mks | length) > 0) %}
with f_kpi as (
    select
        count(*)::numeric as trips_gross,
        coalesce(sum(f."TotalAmount"), 0)::numeric(18, 2) as revenue_gross,
        coalesce(sum(f."TotalAmount") filter (where f."IsAmountUsable"), 0)::numeric(18, 2) as revenue_usable,
        round((sum(f."FareAmount") filter (where f."IsAmountUsable") / nullif(count(*) filter (where f."IsAmountUsable"), 0))::numeric, 6) as avg_fare,
        round((sum(f."TipAmount") filter (where p."IsElectronicTipObservable" and f."FareAmount" > 0 and f."IsAmountUsable")
               / nullif(sum(f."FareAmount") filter (where p."IsElectronicTipObservable" and f."FareAmount" > 0 and f."IsAmountUsable"), 0))::numeric, 6) as tip_rate,
        round((sum(f."TripDistanceMiles") filter (where f."IsDistanceUsable") / nullif(count(*) filter (where f."IsDistanceUsable"), 0))::numeric, 6) as avg_distance,
        round((sum(f."TripDurationSeconds") filter (where f."IsTimeUsable") / 60.0 / nullif(count(*) filter (where f."IsTimeUsable"), 0))::numeric, 6) as avg_duration,
        round((sum(f."TripDistanceMiles") filter (where f."IsTimeUsable" and f."IsDistanceUsable") * 3600.0
               / nullif(sum(f."TripDurationSeconds") filter (where f."IsTimeUsable" and f."IsDistanceUsable"), 0))::numeric, 6) as avg_speed,
        round((sum(f."PassengerCount") filter (where f."PassengerGroupKey" <> 0)::numeric / nullif(count(*) filter (where f."PassengerGroupKey" <> 0), 0))::numeric, 6) as avg_passengers,
        round((count(*) filter (where not (f."IsTimeUsable" and f."IsDistanceUsable" and f."IsAmountUsable"))::numeric / nullif(count(*), 0))::numeric, 6) as dq_issue_rate
    from {{ ref('FactTaxiTrip') }} f
    join {{ ref('DimPaymentType') }} p on p."PaymentTypeKey" = f."PaymentTypeKey"
    {% if scoped %}
    where f."PickupDateKey" in (
        select "DateKey" from {{ ref('dim_date') }}
        where month_key in ({{ mks | join(', ') }})
    )
    {% endif %}
),
m_kpi as (
    select
        coalesce(sum(trip_count), 0)::numeric as trips_gross,
        coalesce(sum(revenue_gross), 0)::numeric(18, 2) as revenue_gross,
        coalesce(sum(revenue_net), 0)::numeric(18, 2) as revenue_usable,
        round((sum(fare_net) / nullif(sum(trip_count_amount_ok), 0))::numeric, 6) as avg_fare,
        round((sum(tip_sum_tip_base) / nullif(sum(fare_sum_tip_base), 0))::numeric, 6) as tip_rate,
        round((sum(distance_sum_dist_ok) / nullif(sum(trip_count_dist_ok), 0))::numeric, 6) as avg_distance,
        round((sum(duration_sum_time_ok) / 60.0 / nullif(sum(trip_count_time_ok), 0))::numeric, 6) as avg_duration,
        round((sum(distance_sum_td_ok) * 3600.0 / nullif(sum(duration_sum_td_ok), 0))::numeric, 6) as avg_speed,
        round((sum(passenger_sum_valid)::numeric / nullif(sum(trip_count_passenger_valid), 0))::numeric, 6) as avg_passengers,
        round((sum(trip_count_dq_issue)::numeric / nullif(sum(trip_count), 0))::numeric, 6) as dq_issue_rate
    from {{ ref('agg_trip_daily') }}
    {% if scoped %}
    where pickup_date_key in (
        select "DateKey" from {{ ref('dim_date') }}
        where month_key in ({{ mks | join(', ') }})
    )
    {% endif %}
),
pairs as (
    select 'TRIPS_GROSS' as kpi, m.trips_gross as mart_val, f.trips_gross as fact_val from m_kpi m cross join f_kpi f
    union all select 'REVENUE_GROSS', m.revenue_gross, f.revenue_gross from m_kpi m cross join f_kpi f
    union all select 'REVENUE_USABLE', m.revenue_usable, f.revenue_usable from m_kpi m cross join f_kpi f
    union all select 'AVG_FARE', m.avg_fare, f.avg_fare from m_kpi m cross join f_kpi f
    union all select 'TIP_RATE', m.tip_rate, f.tip_rate from m_kpi m cross join f_kpi f
    union all select 'AVG_DISTANCE', m.avg_distance, f.avg_distance from m_kpi m cross join f_kpi f
    union all select 'AVG_DURATION', m.avg_duration, f.avg_duration from m_kpi m cross join f_kpi f
    union all select 'AVG_SPEED', m.avg_speed, f.avg_speed from m_kpi m cross join f_kpi f
    union all select 'AVG_PASSENGERS', m.avg_passengers, f.avg_passengers from m_kpi m cross join f_kpi f
    union all select 'DQ_ISSUE_RATE', m.dq_issue_rate, f.dq_issue_rate from m_kpi m cross join f_kpi f
)
select * from pairs
where mart_val is distinct from fact_val
