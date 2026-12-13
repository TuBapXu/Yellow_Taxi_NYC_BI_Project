# UP01 · Bàn giao metadata và lịch Mage

**Ngày kiểm tra 13/12/2026.** Đã chạy hai lần trên DW_DB bằng PostgreSQL 16.4. Mage 0.9.79 đọc lại đúng lịch khi scheduler đang dừng. Không chạy ETL, không cập nhật dữ liệu Fact và không đánh dấu file lịch sử là đã công bố.

## Kết quả và bằng chứng

| Kiểm tra | Kết quả | Bằng chứng |
|---|---|---|
| U1, U2, U6 | Cài mới, nâng cấp với 10 trạng thái, rollback khi cố ý gây lỗi trước COMMIT | [Nhật ký thử](U1-U6.txt) |
| U3 | Chạy lại giữ LSET, ngưỡng DQ 90 dặm và KPI 0,03 đã đặt trên DB thử. Phát hiện cột sai kiểu. | [Bộ kiểm thử](../../scripts/test_up01.py) |
| U4, U5 | Đủ 26 mã so với macro và test dbt. Đã kiểm tra ba cửa sổ ngày, bốn ngưỡng, 10 phép tính KPI trên mẫu hai chuyến và 13 ca dữ liệu không hợp lệ. | [Kết quả](U1-U6.txt) |
| U7 | Chạy đồng bộ hai lần trên bản sao. Không tạo thêm lượt chạy và không đổi các lịch khác. | [Mage thử](U7.txt) |
| U8 | Hai lần COMMIT trên DW_DB, số bản ghi seed mới lần hai bằng 0. Giữ nguyên 37 manifest và 42 batch. | [Trước](U8-before.txt), [lần 1](U8-run1.txt), [lần 2](U8-run2.txt), [sau](U8-after.txt), [SQL đối chiếu](U8-verify.txt) |
| U8 | Mage đọc lại duy nhất một lịch tháng, trạng thái active. Chỉ thay schedule_interval và updated_at của lịch này. Hai lịch một lần và 6 lượt chạy cũ giữ nguyên. | [Lịch đọc lại](U8-Mage.txt) |

Bản đối chiếu dùng MD5 trên tập bản ghi metadata đã sắp theo khóa. Với 21 bảng DDS/staging, đối chiếu mã tệp vật lý và kích thước quan hệ, không quét lại 65 GB Fact. Các số dòng hiển thị trong báo cáo là số khai báo trong manifest. Lịch thực tế được kiểm tra bằng mô hình PipelineSchedule của Mage và SQLite. Giao diện bản sao yêu cầu đăng nhập nên không có ảnh UI. Không có lượt chạy định kỳ thực tế trong đợt kiểm tra này.

## Quy trình triển khai lại

Từ thư mục chứa compose.yaml, chạy bộ kiểm thử với Docker và Python 3. Bộ thử tự tạo PostgreSQL tách mạng, lưu trong bộ nhớ và dừng khi hoàn tất.

```powershell
python scripts/test_up01.py
```

Kho mới chạy lần lượt [01_init.sql](../../postgres/init/01_init.sql) và [02_metadata_upgrade.sql](../../postgres/init/02_metadata_upgrade.sql). Với volume đã có dữ liệu, sao lưu schema meta, YAML và DB lịch trước. Kiểm tra không có batch đang chạy. Dùng đúng tên DB, user và đường dẫn mount. Khi dịch vụ postgres của Compose đã sẵn sàng, chạy lệnh sau hai lần rồi kiểm tra kết quả.

```powershell
docker compose exec -T postgres psql -X -v ON_ERROR_STOP=1 -U postgres -d DW_DB -f /docker-entrypoint-initdb.d/02_metadata_upgrade.sql
Get-Content -Raw -Encoding utf8 postgres/verify_up01.sql | docker compose exec -T postgres psql -X -v ON_ERROR_STOP=1 -U postgres -d DW_DB
```

Trên máy thực hiện, Windows giữ dải cổng 5433–5532. Đã dùng PostgreSQL 16 tạm chỉ qua Unix socket, không mở cổng, gắn đúng volume khi container chính đã dừng. Không chạy đồng thời hai PostgreSQL trên cùng volume. Không xóa volume. Các container tạm đã dừng. Cấu hình port của dự án vẫn giữ nguyên.

Với Mage dùng SQLite đã có lịch, dừng scheduler trước khi áp dụng. [Script](../../scripts/create_mage_triggers.py) chỉ đồng bộ lịch tháng hiện hữu theo [YAML](../../lab_project/pipelines/master_etl_pipeline/triggers.yaml). Nếu cài mới, nhập triggers.yaml bằng Mage trước. Thay tên image nếu dùng tên Compose khác.

```powershell
$mount = "type=bind,source=$((Get-Location).Path),target=/src,readonly"
$state = "type=bind,source=$((Get-Location).Path)\mage_data\lab_project,target=/state"
$image = 'yellow_taxi_nyc_bi_project-mage'
docker run --rm --network none --mount $mount --entrypoint python $image /src/scripts/create_mage_triggers.py --test
docker run --rm --network none --mount $mount --mount $state --entrypoint python $image /src/scripts/create_mage_triggers.py --database /state/mage-ai.db --apply
docker run --rm --network none --mount $mount --entrypoint python $image /src/scripts/create_mage_triggers.py
```

Cron `0 0 5 * *` chạy ngày 5 lúc 00:00 UTC, tức 07:00 Việt Nam. Đã xác nhận hai kỳ tiếp theo là 05/01 và 05/02/2027. Kiểm soát các file chờ nạp trước khi cho scheduler hoạt động trở lại.

## Hợp đồng cho UP02

Dùng ngày đầu tháng từ tên file. Khoảng hiệu lực cấu hình bao gồm đầu kỳ, loại trừ cuối kỳ. Cả hai biên ngày kiểm tra chuyến đều được tính. Truy vấn một lần mỗi file, giữ cố định kết quả và phiên bản trong lượt chạy.

```sql
SELECT * FROM meta.dq_date_window(DATE '2023-12-01');
SELECT * FROM meta.dq_date_window(DATE '2024-01-01');

SELECT rule_group, rule_code, rule_version, params
FROM meta.dq_rule_config
WHERE is_active AND daterange(effective_from, effective_to, '[)') @> DATE '2024-01-01'
ORDER BY rule_group, rule_code;
```

- Tháng 12/2023 giữ miền 31/12/2020–01/01/2024. Tháng 01/2024 dùng 31/12/2023–01/02/2024. Nếu sai tháng hoặc thiếu cấu hình ngày, hàm báo lỗi.
- 17 mã thời gian, quãng đường và tiền quyết định ba cờ usable. Chín cảnh báo thuộc tính tách riêng. Xem 26 mã cùng JSON trong [migration](../../postgres/init/02_metadata_upgrade.sql). Các khóa chính gồm max_seconds, max_miles, max_usd, tolerance_usd, min_count và max_count.
- Chưa sửa dbt hoặc tái nạp 01/2024. File này vẫn có 2.964.624 dòng raw, fact_rows khai báo bằng 0. Cần đối soát theo SHA và dữ liệu thật trước khi công nhận.
- Mười KPI v1.0 dùng công thức tỷ số tổng, mẫu bằng 0 trả NULL. Áp dụng filter_spec trước tổng hợp. IsElectronicTipObservable lấy từ DimPaymentType. Ngưỡng cảnh báo để NULL chờ thống nhất. Hai ngưỡng thử ở U3 chỉ tồn tại trong DB tạm.

## Hợp đồng cho UP03 và UP04

- Cả hai watermark đều khởi tạo NULL. Khi nhận run, gắn CET và active_run_id cùng lúc. Sau khi toàn bộ file qua kiểm toán, chốt LSET bằng CET, ghi last_success_run_id rồi xóa CET và active_run_id trong cùng giao dịch. Không tăng LSET khi chỉ SKIP hoặc thất bại.
- Nhật ký ghi một dòng cho mỗi lần thử của block theo pipeline_name, run_id, block_uuid, file_id và attempt_no. Block chung có file_id NULL. Ghi batch riêng cho từng file. Ghi SHA và phiên bản DQ vào details. Lọc pipeline_name khi tạo monitor để tách lần kiểm tra metadata_upgrade.
- Luồng đích dùng PENDING → PROCESSING → STAGED → FACT_LOADED → AUDITED → PUBLISHED. Khi lỗi ghi FAILED. Ràng buộc mới kiểm soát tập giá trị, thứ tự chuyển do các block thực hiện ở UP03–UP04. Trước khi phát hành PUBLISHED đầu tiên, sửa cả hai nhánh xử lý trạng thái trong scanner.
- Giữ tương thích SUCCESS, COMPLETED_WITH_QUARANTINE và MISMATCH. Không tự chuyển SUCCESS cũ thành PUBLISHED. Khi rollback, giữ nguyên dữ liệu phát sinh, dừng lịch liên quan và khôi phục riêng cấu hình lịch hoặc dùng migration sửa lỗi. Không xóa schema meta.
