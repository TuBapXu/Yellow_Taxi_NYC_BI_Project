{{ config(tags=['bi_mart']) }}
-- Kiểm tra 0 khóa ngoại mồ côi trên toàn bộ 7 bảng mart A1..A7
select 'A1_pickup_date' as fk_check, count(*) as orphans from {{ ref('agg_trip_daily') }} a left join {{ ref('dim_date') }} d on d."DateKey" = a.pickup_date_key where d."DateKey" is null having count(*) > 0
union all
select 'A1_pickup_zone', count(*) from {{ ref('agg_trip_daily') }} a left join {{ ref('dim_zone') }} d on d."ZoneKey" = a.pickup_zone_key where d."ZoneKey" is null having count(*) > 0
union all
select 'A1_vendor', count(*) from {{ ref('agg_trip_daily') }} a left join {{ ref('DimVendor') }} d on d."VendorKey" = a.vendor_key where d."VendorKey" is null having count(*) > 0
union all
select 'A2_month', count(*) from {{ ref('agg_trip_hourly') }} a left join {{ ref('dim_month') }} d on d.month_key = a.month_key where d.month_key is null having count(*) > 0
union all
select 'A2_hour', count(*) from {{ ref('agg_trip_hourly') }} a left join {{ ref('dim_hour') }} d on d.hour_key = a.pickup_hour_key where d.hour_key is null having count(*) > 0
union all
select 'A2_zone', count(*) from {{ ref('agg_trip_hourly') }} a left join {{ ref('dim_zone') }} d on d."ZoneKey" = a.pickup_zone_key where d."ZoneKey" is null having count(*) > 0
union all
select 'A2_vendor', count(*) from {{ ref('agg_trip_hourly') }} a left join {{ ref('DimVendor') }} d on d."VendorKey" = a.vendor_key where d."VendorKey" is null having count(*) > 0
union all
select 'A3_month', count(*) from {{ ref('agg_zone_activity') }} a left join {{ ref('dim_month') }} d on d.month_key = a.month_key where d.month_key is null having count(*) > 0
union all
select 'A3_hour', count(*) from {{ ref('agg_zone_activity') }} a left join {{ ref('dim_hour') }} d on d.hour_key = a.hour_key where d.hour_key is null having count(*) > 0
union all
select 'A3_zone', count(*) from {{ ref('agg_zone_activity') }} a left join {{ ref('dim_zone') }} d on d."ZoneKey" = a.zone_key where d."ZoneKey" is null having count(*) > 0
union all
select 'A4_date', count(*) from {{ ref('agg_rhythm') }} a left join {{ ref('dim_date') }} d on d."DateKey" = a.date_key where d."DateKey" is null having count(*) > 0
union all
select 'A4_hour', count(*) from {{ ref('agg_rhythm') }} a left join {{ ref('dim_hour') }} d on d.hour_key = a.hour_key where d.hour_key is null having count(*) > 0
union all
select 'A5_month', count(*) from {{ ref('agg_trip_profile') }} a left join {{ ref('dim_month') }} d on d.month_key = a.month_key where d.month_key is null having count(*) > 0
union all
select 'A5_rate', count(*) from {{ ref('agg_trip_profile') }} a left join {{ ref('DimRateCode') }} d on d."RateCodeKey" = a.rate_code_key where d."RateCodeKey" is null having count(*) > 0
union all
select 'A5_pax', count(*) from {{ ref('agg_trip_profile') }} a left join {{ ref('DimPassengerGroup') }} d on d."PassengerGroupKey" = a.passenger_group_key where d."PassengerGroupKey" is null having count(*) > 0
union all
select 'A5_dist', count(*) from {{ ref('agg_trip_profile') }} a left join {{ ref('DimDistanceBand') }} d on d."DistanceBandKey" = a.distance_band_key where d."DistanceBandKey" is null having count(*) > 0
union all
select 'A5_payment', count(*) from {{ ref('agg_trip_profile') }} a left join {{ ref('DimPaymentType') }} d on d."PaymentTypeKey" = a.payment_type_key where d."PaymentTypeKey" is null having count(*) > 0
union all
select 'A6_month', count(*) from {{ ref('agg_route_monthly') }} a left join {{ ref('dim_month') }} d on d.month_key = a.month_key where d.month_key is null having count(*) > 0
union all
select 'A6_route', count(*) from {{ ref('agg_route_monthly') }} a left join {{ ref('dim_route') }} d on d.route_key = a.route_key where d.route_key is null having count(*) > 0
union all
select 'A6_pickup_zone', count(*) from {{ ref('agg_route_monthly') }} a left join {{ ref('dim_zone') }} d on d."ZoneKey" = a.pickup_zone_key where d."ZoneKey" is null having count(*) > 0
union all
select 'A7_month', count(*) from {{ ref('agg_payment_monthly') }} a left join {{ ref('dim_month') }} d on d.month_key = a.month_key where d.month_key is null having count(*) > 0
union all
select 'A7_zone', count(*) from {{ ref('agg_payment_monthly') }} a left join {{ ref('dim_zone') }} d on d."ZoneKey" = a.pickup_zone_key where d."ZoneKey" is null having count(*) > 0
union all
select 'A7_payment', count(*) from {{ ref('agg_payment_monthly') }} a left join {{ ref('DimPaymentType') }} d on d."PaymentTypeKey" = a.payment_type_key where d."PaymentTypeKey" is null having count(*) > 0
