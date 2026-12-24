{{ config(
    materialized='view',
    alias='v_trip_detail',
    post_hook="alter view {{ this }} set (security_invoker = true)"
) }}

-- One row per TripKey. Leave the pickup date key unchanged for index scans.
-- This view serves the Power BI drill-through and stores no copy of the fact.
select
    f."PickupDateKey",
    f."PickupZoneKey",
    f."VendorKey",
    f."PaymentTypeKey",
    f."RateCodeKey",
    f."DistanceBandKey",
    f."PassengerGroupKey",
    f."TripKey",
    f."PassengerCount",
    f."TripDistanceMiles",
    f."TripDurationSeconds",
    f."TotalAmount",
    f."TipAmount",
    f."IsAmountUsable",
    d1."FullDate" as "PickupDate",
    case when f."PickupTimeKey" <> 0 then t1."TimeLabel" end as "PickupTime",
    case when f."DropoffDateKey" <> 0 then d2."FullDate" end as "DropoffDate",
    case when f."DropoffTimeKey" <> 0 then t2."TimeLabel" end as "DropoffTime",
    z1."ZoneName" as "PickupZone",
    z2."ZoneName" as "DropoffZone",
    v."VendorName" as "Vendor",
    pay."PaymentTypeName" as "Payment"
from {{ ref('FactTaxiTrip') }} f
left join {{ ref('DimDate') }} d1 on d1."DateKey" = f."PickupDateKey"
left join {{ ref('DimDate') }} d2 on d2."DateKey" = f."DropoffDateKey"
left join {{ ref('DimTime') }} t1 on t1."TimeKey" = f."PickupTimeKey"
left join {{ ref('DimTime') }} t2 on t2."TimeKey" = f."DropoffTimeKey"
left join {{ ref('DimZone') }} z1 on z1."ZoneKey" = f."PickupZoneKey"
left join {{ ref('DimZone') }} z2 on z2."ZoneKey" = f."DropoffZoneKey"
left join {{ ref('DimVendor') }} v on v."VendorKey" = f."VendorKey"
left join {{ ref('DimPaymentType') }} pay on pay."PaymentTypeKey" = f."PaymentTypeKey"
