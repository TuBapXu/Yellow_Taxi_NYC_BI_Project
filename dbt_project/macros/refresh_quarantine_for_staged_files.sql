{#
  UP02 (nbinh) + UP05+ - Bước quarantine tự động của luồng nạp: chạy sau khi dựng view staging, trước khi nạp Fact.
  Với MỖI file đang có trong staging.raw_yellow_trips (hoặc danh sách target_files chỉ định):
  thay toàn bộ dòng quarantine của đúng file đó (replace_quarantine_for_file_sql) và ghi lại
  meta.file_manifest.quarantine_rows, trong cùng một transaction.
  - Chạy lại không nhân đôi; file nạp lại đã sạch thì quarantine cũ của nó được dọn về 0.
  - Không đụng quarantine của các file không thuộc phạm vi xử lý (bảo vệ checkpoint đa file).
  - Lỗi giữa chừng: rollback, quarantine cũ còn nguyên, dbt trả mã lỗi khác 0.

  Chạy:
    dbt run-operation refresh_quarantine_for_staged_files
    dbt run-operation refresh_quarantine_for_staged_files --args '{"target_files": ["yellow_tripdata_2024-01.parquet"]}'
#}
{% macro refresh_quarantine_for_staged_files(target_files=none) %}
    {% if target_files is not none and (target_files | length) > 0 %}
        {% set files = target_files %}
    {% else %}
        {% set files = run_query('select distinct source_file_name from ' ~ source('staging', 'raw_yellow_trips') ~ ' order by 1').columns[0].values() %}
    {% endif %}
    {% if files | length == 0 %}
        {{ log('==> quarantine: staging.raw_yellow_trips dang rong, khong co file de xu ly', info=True) }}
    {% endif %}
    {% for file_name in files %}
        {% set f = file_name | replace("'", "''") %}
        {% do run_query(
            'begin;\n' ~ replace_quarantine_for_file_sql(file_name) ~ "
            update meta.file_manifest
            set quarantine_rows = (select count(*) from staging.quarantine where source_file_name = '" ~ f ~ "'),
                last_updated_at = current_timestamp
            where file_name = '" ~ f ~ "';
            commit;"
        ) %}
        {% set cnt = run_query("select count(*) from staging.quarantine where source_file_name = '" ~ f ~ "'").columns[0].values()[0] %}
        {{ log('==> quarantine: ' ~ file_name ~ ' = ' ~ cnt ~ ' dong', info=True) }}
    {% endfor %}
{% endmacro %}
