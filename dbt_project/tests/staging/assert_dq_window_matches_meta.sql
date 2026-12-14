-- UP02 (nbinh): cửa sổ ngày và phiên bản rule mà dbt tính phải trùng với hàm chuẩn meta.dq_date_window của UP01,
-- cho mọi tháng từ 2021-01 đến hết 2030-12 (phạm vi DimDate). Trả về tháng bị lệch.
with files as (
    select 'yellow_tripdata_' || to_char(m, 'YYYY-MM') || '.parquet' as source_file_name
    from generate_series(date '2021-01-01', date '2030-12-01', interval '1 month') m
),
dq as (
    {{ dq_rules_by_file('select source_file_name from files') }}
)
select dq.file_month, dq.rule_version, dq.domain_start, dq.domain_end,
       w.rule_version as meta_version, w.domain_start as meta_start, w.domain_end as meta_end
from dq
cross join lateral meta.dq_date_window(dq.file_month) w
where (dq.rule_version, dq.domain_start, dq.domain_end) is distinct from (w.rule_version, w.domain_start, w.domain_end)
