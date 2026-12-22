{{ config(tags=['bi_mart']) }}
-- Đối soát doanh thu gộp & doanh thu thuần trên các bảng mart với dds."FactTaxiTrip".
-- Khi chạy Incremental (có mart_month_keys): đối soát A1 vs Fact trên đúng tháng mới (qua idx_fact_pickup_date)
-- và đối soát chéo toàn bộ lịch sử giữa A1 với A2, A5, A6, A7 ngay trên tầng Mart (~1s).
{% set mks = var('mart_month_keys', none) %}
{% set scoped = (mks is not none and (mks | length) > 0) %}
{% if scoped %}
with fact_rev as (
    select
        coalesce(sum("TotalAmount"), 0)::numeric(18, 2) as fact_gross,
        coalesce(sum("TotalAmount") filter (where "IsAmountUsable"), 0)::numeric(18, 2) as fact_net
    from {{ ref('FactTaxiTrip') }}
    where "PickupDateKey" in (
        select "DateKey" from {{ ref('dim_date') }}
        where month_key in ({{ mks | join(', ') }})
    )
),
a1_scoped as (
    select
        coalesce(sum(revenue_gross), 0)::numeric(18, 2) as a1_gross,
        coalesce(sum(revenue_net), 0)::numeric(18, 2) as a1_net
    from {{ ref('agg_trip_daily') }}
    where pickup_date_key in (
        select "DateKey" from {{ ref('dim_date') }}
        where month_key in ({{ mks | join(', ') }})
    )
),
a1_full as (
    select coalesce(sum(revenue_net), 0)::numeric(18, 2) as a1_net_all
    from {{ ref('agg_trip_daily') }}
),
checks as (
    select 'A1_scoped_revenue_gross' as check_name, (select a1_gross from a1_scoped) as mart_val, (select fact_gross from fact_rev) as fact_val
    union all
    select 'A1_scoped_revenue_net', (select a1_net from a1_scoped), (select fact_net from fact_rev)
    union all
    select 'A2_full_vs_A1_revenue_net', coalesce(sum(revenue_net), 0)::numeric(18, 2), (select a1_net_all from a1_full)
    from {{ ref('agg_trip_hourly') }}
    union all
    select 'A5_full_vs_A1_revenue_net', coalesce(sum(revenue_net), 0)::numeric(18, 2), (select a1_net_all from a1_full)
    from {{ ref('agg_trip_profile') }}
    union all
    select 'A6_full_vs_A1_revenue_net', coalesce(sum(revenue_net), 0)::numeric(18, 2), (select a1_net_all from a1_full)
    from {{ ref('agg_route_monthly') }}
    union all
    select 'A7_full_vs_A1_revenue_net', coalesce(sum(revenue_net), 0)::numeric(18, 2), (select a1_net_all from a1_full)
    from {{ ref('agg_payment_monthly') }}
)
select check_name, mart_val, fact_val, (mart_val - fact_val) as diff
from checks
where mart_val <> fact_val
{% else %}
with fact_rev as (
    select
        coalesce(sum("TotalAmount"), 0)::numeric(18, 2) as fact_gross,
        coalesce(sum("TotalAmount") filter (where "IsAmountUsable"), 0)::numeric(18, 2) as fact_net
    from {{ ref('FactTaxiTrip') }}
),
checks as (
    select 'A1_revenue_gross' as check_name, coalesce(sum(revenue_gross), 0)::numeric(18, 2) as mart_val, (select fact_gross from fact_rev) as fact_val
    from {{ ref('agg_trip_daily') }}
    union all
    select 'A1_revenue_net', coalesce(sum(revenue_net), 0)::numeric(18, 2), (select fact_net from fact_rev)
    from {{ ref('agg_trip_daily') }}
    union all
    select 'A2_revenue_net', coalesce(sum(revenue_net), 0)::numeric(18, 2), (select fact_net from fact_rev)
    from {{ ref('agg_trip_hourly') }}
    union all
    select 'A5_revenue_net', coalesce(sum(revenue_net), 0)::numeric(18, 2), (select fact_net from fact_rev)
    from {{ ref('agg_trip_profile') }}
    union all
    select 'A6_revenue_net', coalesce(sum(revenue_net), 0)::numeric(18, 2), (select fact_net from fact_rev)
    from {{ ref('agg_route_monthly') }}
    union all
    select 'A7_revenue_net', coalesce(sum(revenue_net), 0)::numeric(18, 2), (select fact_net from fact_rev)
    from {{ ref('agg_payment_monthly') }}
)
select check_name, mart_val, fact_val, (mart_val - fact_val) as diff
from checks
where mart_val <> fact_val
{% endif %}
