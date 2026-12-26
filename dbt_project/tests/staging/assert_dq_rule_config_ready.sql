-- UP02 (nbinh): với mọi file đang ở staging, meta.dq_rule_config phải khai báo đủ 26 rule, mỗi rule đúng 1 dòng
-- (bật hoặc tắt) cho tháng của file, đúng nhóm và cùng một phiên bản. Được tắt rule bằng is_active = false
-- (dq_rules.sql bỏ qua rule tắt qua cờ on_<mã>), nhưng phải tắt có chủ đích: rule không có dòng nào thì vẫn chặn.
-- DATE_OUT_OF_DOMAIN luôn phải bật vì meta.dq_date_window và phiên bản của file đọc từ rule này.
-- MONEY_ROUNDED đang bật thì phải giữ decimal_places = 2 vì cột tiền ở staging/Fact là NUMERIC(18,2) theo Data Contract.
with files as (
    select distinct f.source_file_name, {{ dq_file_month('f.source_file_name') }} as file_month
    from {{ ref('stg_yellow_trips_source') }} f
),
expected(rule_group, rule_code) as (
    values
    {%- for grp, codes in dq_rule_catalog().items() %}{% set last_group = loop.last %}{% for code in codes %}
        ('{{ grp }}', '{{ code }}'){{ "," if not (last_group and loop.last) }}
    {%- endfor %}{% endfor %}
),
declared as (
    select f.source_file_name, d.rule_group, d.rule_code, d.rule_version, d.is_active, d.params
    from files f
    join {{ source('meta', 'dq_rule_config') }} d
      on daterange(d.effective_from, d.effective_to, '[)') @> f.file_month
)
select f.source_file_name, e.rule_code, 'RULE_NOT_DECLARED' as problem
from files f
cross join expected e
where not exists (
    select 1 from declared d where d.source_file_name = f.source_file_name and d.rule_code = e.rule_code
)

union all
select d.source_file_name, d.rule_code, 'RULE_DECLARED_TWICE'
from declared d
join expected e on e.rule_code = d.rule_code
group by d.source_file_name, d.rule_code
having count(*) > 1

union all
select d.source_file_name, d.rule_code, 'RULE_GROUP_MISMATCH'
from declared d
join expected e on e.rule_code = d.rule_code
where d.rule_group <> e.rule_group

union all
select f.source_file_name, 'DATE_OUT_OF_DOMAIN', 'LOCKED_RULE_INACTIVE'
from files f
where not exists (
    select 1 from declared d
    where d.source_file_name = f.source_file_name and d.rule_code = 'DATE_OUT_OF_DOMAIN' and d.is_active
)

union all
select d.source_file_name, d.rule_code, 'RULE_NOT_IMPLEMENTED_IN_DBT'
from declared d
where d.is_active and not exists (select 1 from expected e where e.rule_code = d.rule_code)

union all
select d.source_file_name, null, 'MIXED_RULE_VERSIONS'
from declared d
join expected e on e.rule_code = d.rule_code
group by d.source_file_name
having count(distinct d.rule_version) > 1

union all
select d.source_file_name, d.rule_code, 'DECIMAL_PLACES_MUST_BE_2'
from declared d
where d.is_active and d.rule_code = 'MONEY_ROUNDED' and (d.params ->> 'decimal_places') is distinct from '2'
