-- UP02 (nbinh): với mọi file đang ở staging, meta.dq_rule_config phải có đủ 26 rule đang bật, đúng nhóm và cùng một
-- phiên bản. Thiếu rule thì dữ liệu lỗi sẽ lọt qua mà không có cờ, nên đây là lỗi chặn chứ không phải cảnh báo.
-- MONEY_ROUNDED phải giữ decimal_places = 2 vì cột tiền ở staging/Fact là NUMERIC(18,2) theo Data Contract.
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
active as (
    select f.source_file_name, d.rule_group, d.rule_code, d.rule_version, d.params
    from files f
    join {{ source('meta', 'dq_rule_config') }} d
      on d.is_active and daterange(d.effective_from, d.effective_to, '[)') @> f.file_month
)
select f.source_file_name, e.rule_code, 'RULE_MISSING_OR_INACTIVE' as problem
from files f
cross join expected e
left join active a
  on a.source_file_name = f.source_file_name and a.rule_code = e.rule_code and a.rule_group = e.rule_group
where a.rule_code is null

union all
select a.source_file_name, a.rule_code, 'RULE_NOT_IMPLEMENTED_IN_DBT'
from active a
where not exists (select 1 from expected e where e.rule_code = a.rule_code)

union all
select a.source_file_name, null, 'MIXED_RULE_VERSIONS'
from active a
group by a.source_file_name
having count(distinct a.rule_version) > 1

union all
select a.source_file_name, a.rule_code, 'DECIMAL_PLACES_MUST_BE_2'
from active a
where a.rule_code = 'MONEY_ROUNDED' and (a.params ->> 'decimal_places') is distinct from '2'
