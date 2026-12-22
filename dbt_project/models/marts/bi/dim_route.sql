{{ config(
    materialized='table',
    alias='dim_route'
) }}

-- Chiều tuyến đón -> trả xây từ các route_key thực tế có trong agg_route_monthly.
-- route_key = pickup_zone_key * 1000 + dropoff_zone_key (ổn định, không đổi giữa các lần build).
with active_routes as (
    select distinct
        route_key,
        (route_key / 1000)::int as pickup_zone_key,
        (route_key % 1000)::int as dropoff_zone_key
    from {{ ref('agg_route_monthly') }}
)
select
    r.route_key,
    r.pickup_zone_key,
    r.dropoff_zone_key,
    pz."ZoneName" as pickup_zone_name,
    pz."BoroughName" as pickup_borough,
    dz."ZoneName" as dropoff_zone_name,
    dz."BoroughName" as dropoff_borough,
    (pz."ZoneName" || ' → ' || dz."ZoneName")::varchar(220) as route_label,
    (r.pickup_zone_key not in (0, 264, 265) and r.dropoff_zone_key not in (0, 264, 265))::boolean as is_nyc_route
from active_routes r
join {{ ref('DimZone') }} pz on pz."ZoneKey" = r.pickup_zone_key
join {{ ref('DimZone') }} dz on dz."ZoneKey" = r.dropoff_zone_key
order by r.route_key
