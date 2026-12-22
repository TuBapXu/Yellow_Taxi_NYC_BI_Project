{{ config(
    materialized='table',
    alias='dim_zone'
) }}

-- Chiều khu vực cho Power BI (bỏ ZoneGeometry, bổ sung area_km2, centroid_lon/lat theo chuẩn B03 MR05)
select
    z."ZoneKey",
    z."LocationID",
    z."ZoneName",
    z."BoroughName",
    z."ServiceZone",
    z."HasGeometry",
    z."MappingStatus",
    z."MetadataVersion",
    case
        when z."HasGeometry" and z."ZoneGeometry" is not null
            then round((st_area(z."ZoneGeometry"::geography) / 1e6)::numeric, 3)
        else null::numeric
    end as area_km2,
    case
        when z."HasGeometry" and z."ZoneGeometry" is not null
            then round(st_x(st_pointonsurface(z."ZoneGeometry"))::numeric, 6)
        else null::numeric
    end as centroid_lon,
    case
        when z."HasGeometry" and z."ZoneGeometry" is not null
            then round(st_y(st_pointonsurface(z."ZoneGeometry"))::numeric, 6)
        else null::numeric
    end as centroid_lat,
    (z."ZoneKey" not in (0, 264, 265))::boolean as is_nyc_zone
from {{ ref('DimZone') }} z
order by z."ZoneKey"
