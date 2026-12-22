{% set use_row_delete = var('b01_use_mock', false) or var('fact_full_reload', false) %}
{% set use_fast_append = var('s03_fast_append', false) %}
{{ config(
    materialized='incremental',
    alias='FactTaxiTrip',
    quoting={'identifier': true},
    unique_key='"TripKey"' if use_row_delete else None,
    incremental_strategy='delete+insert' if use_row_delete else ('append' if use_fast_append else 'fact_hybrid_merge'),
    pre_hook=[
        "SET LOCAL synchronous_commit = off;",
        "SET LOCAL work_mem = '256MB';",
        "SET LOCAL jit = off;"
    ],
    post_hook=[
        "{{ log_fact_hybrid_stats() }}"
    ]
) }}

{#
  TASK T02 (TTU) & S03 (STINH) - MÔ HÌNH FACT TRUNG TÂM dds."FactTaxiTrip" (SINGLE DDS v1.3)
  - Grain: 1 dòng / 1 giao dịch chuyến xe riêng lẻ kết thúc thành công
  - 11 Role-playing Foreign Keys với quy ước khóa mặc định Key = 0 (Zero Orphaned FKs)
  - 33 Cột tinh gọn theo Data Contract v1.3 (giữ StoreAndFwdFlag; chuẩn hóa SourceFileID & LoadBatchKey)
  - Hỗ trợ s03_fast_append=true cho Bulk Load và Hybrid Incremental (fact_hybrid_merge: APPEND tháng mới / ROW_MERGE tệp sửa)
#}

with flagged_trips as (
    select *
    from {{ ref('stg_trips_flagged') }} f
    {% if is_incremental() and not var('b01_use_mock', false) and not var('fact_full_reload', false) %}
        {% if var('source_file_name', none) is not none %}
            where f.source_file_name = '{{ var("source_file_name") | replace("'", "''") }}'
        {% elif var('source_file_names', none) is not none %}
            where f.source_file_name in (
                {% for fname in var('source_file_names') %}
                    '{{ fname | replace("'", "''") }}'{% if not loop.last %}, {% endif %}
                {% endfor %}
            )
        {% elif var('load_batch_id', none) is not none %}
            where f.load_batch_id = '{{ var("load_batch_id") }}'
        {% else %}
            where f.loaded_at_utc >= (
                select coalesce(max(bl.started_at at time zone 'UTC'), '1970-01-01'::timestamp)
                from {{ this }} t
                join meta.batch_log bl on bl.batch_key = t."LoadBatchKey"
            )
        {% endif %}
    {% endif %}
),

file_manifest as (
    select file_id, file_name, file_sha256 from meta.file_manifest
),

batch_log as (
    select batch_key, batch_id from meta.batch_log
),

dim_date_pickup as (
    select "DateKey", "FullDate" from {{ ref('DimDate') }}
),

dim_date_dropoff as (
    select "DateKey", "FullDate" from {{ ref('DimDate') }}
),

dim_time_pickup as (
    select "TimeKey" from {{ ref('DimTime') }}
),

dim_time_dropoff as (
    select "TimeKey" from {{ ref('DimTime') }}
),

dim_zone_pickup as (
    select "ZoneKey", "LocationID" from {{ ref('DimZone') }}
),

dim_zone_dropoff as (
    select "ZoneKey", "LocationID" from {{ ref('DimZone') }}
),

dim_vendor as (
    select "VendorKey", "VendorID" from {{ ref('DimVendor') }}
),

dim_payment as (
    select "PaymentTypeKey", "PaymentTypeCode" from {{ ref('DimPaymentType') }}
),

dim_rate as (
    select "RateCodeKey", "RateCodeID" from {{ ref('DimRateCode') }}
),

dim_passenger_group as (
    select "PassengerGroupKey", "MinPassengerCount", "MaxPassengerCount" from {{ ref('DimPassengerGroup') }}
),

dim_distance_band as (
    select "DistanceBandKey" from {{ ref('DimDistanceBand') }}
)

select
    -- 1. Khóa chính tăng dần bất biến (Primary Key - BIGINT: YYYYMM * 10^9 + source_row_number)
    f.trip_id::bigint                                                       as "TripKey",

    -- 2. Hệ thống 11 Khóa ngoại Role-playing (Bắt buộc NOT NULL, Mặc định = 0)
    coalesce(pd."DateKey", 0)::int                                         as "PickupDateKey",
    coalesce(dd."DateKey", 0)::int                                         as "DropoffDateKey",
    coalesce(pt."TimeKey", 0)::int                                         as "PickupTimeKey",
    coalesce(dt."TimeKey", 0)::int                                         as "DropoffTimeKey",
    coalesce(pz."ZoneKey", 0)::int                                         as "PickupZoneKey",
    coalesce(dz."ZoneKey", 0)::int                                         as "DropoffZoneKey",
    coalesce(v."VendorKey", 0)::int                                        as "VendorKey",
    coalesce(p."PaymentTypeKey", 0)::int                                   as "PaymentTypeKey",
    coalesce(r."RateCodeKey", 0)::int                                      as "RateCodeKey",
    coalesce(pg."PassengerGroupKey", 0)::int                               as "PassengerGroupKey",
    coalesce(b."DistanceBandKey", 0)::int                                  as "DistanceBandKey",

    -- 3. Thuộc tính nguồn giữ lại theo quyết định nhóm (lưu tạm đồng hồ taxi)
    f.store_and_fwd_flag                                                   as "StoreAndFwdFlag",

    -- 4. Hệ thống 12 Thước đo định lượng (Base Measures; số chuyến dùng COUNT(*))
    f.passenger_count                                                      as "PassengerCount",
    f.trip_distance                                                        as "TripDistanceMiles",
    f.trip_duration_seconds                                                as "TripDurationSeconds",
    f.fare_amount                                                          as "FareAmount",
    f.extra                                                                as "Extra",
    f.mta_tax                                                              as "MtaTax",
    f.tip_amount                                                           as "TipAmount",
    f.tolls_amount                                                         as "TollsAmount",
    f.improvement_surcharge                                                as "ImprovementSurcharge",
    f.congestion_surcharge                                                 as "CongestionSurcharge",
    f.airport_fee                                                          as "AirportFee",
    f.total_amount                                                         as "TotalAmount",

    -- 5. Khung cờ chất lượng dữ liệu (5 trường; HasDQIssue suy ra từ 3 cờ usable; rule_version lưu ở meta.batch_log)
    f.is_time_usable                                                       as "IsTimeUsable",
    f.is_distance_usable                                                   as "IsDistanceUsable",
    f.is_amount_usable                                                     as "IsAmountUsable",
    f.data_quality_flags                                                   as "DataQualityFlags",
    f.attribute_quality_flags                                              as "AttributeQualityFlags",

    -- 6. Thuộc tính truy vết nguồn gốc gọn nhẹ (nối logic về meta.file_manifest & meta.batch_log)
    f.source_row_number                                                    as "SourceRowNumber",
    coalesce(mf.file_id, 0)::int                                           as "SourceFileID",
    coalesce(bl.batch_key, 0)::int                                         as "LoadBatchKey"

from flagged_trips f
left join file_manifest mf
    on mf.file_name = f.source_file_name
   and mf.file_sha256 = f.source_file_sha256
left join batch_log bl
    on bl.batch_id = f.load_batch_id
left join dim_date_pickup pd
    on pd."FullDate" = f.pickup_datetime::date
left join dim_date_dropoff dd
    on dd."FullDate" = f.dropoff_datetime::date
left join dim_time_pickup pt
    on pt."TimeKey" = extract(hour from f.pickup_datetime)::int * 60 + extract(minute from f.pickup_datetime)::int + 1
left join dim_time_dropoff dt
    on dt."TimeKey" = extract(hour from f.dropoff_datetime)::int * 60 + extract(minute from f.dropoff_datetime)::int + 1
left join dim_zone_pickup pz
    on pz."LocationID" = f.pu_location_id
left join dim_zone_dropoff dz
    on dz."LocationID" = f.do_location_id
left join dim_vendor v
    on v."VendorID" = f.vendor_id
left join dim_payment p
    on p."PaymentTypeCode" = f.payment_type
left join dim_rate r
    on r."RateCodeID" = f.rate_code_id
left join dim_passenger_group pg
    on f.passenger_count between pg."MinPassengerCount" and pg."MaxPassengerCount"
left join dim_distance_band b
    on b."DistanceBandKey" = case
        when f.trip_distance is null or f.trip_distance < 0 then 0
        when f.trip_distance = 0 then 1
        when f.trip_distance <= 2 then 2
        when f.trip_distance <= 5 then 3
        when f.trip_distance <= 100 then 4
        else 5
    end