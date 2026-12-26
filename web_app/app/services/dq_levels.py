"""Mức ngưỡng để xem trước số chuyến vi phạm khi đổi ngưỡng rule (đếm trên dữ liệu đã nạp).

Mỗi tham số chỉnh được trên web có một danh sách mức. Lúc "Tính lại số liệu", service đếm số chuyến
vượt từng mức theo năm của file. Biểu thức khớp với macro dbt dq_rules.sql (bảng Fact giữ giá trị gốc):
  DISTANCE_OUTLIER   trip_distance > max_miles
  DURATION_OVER_24H  trip_duration_seconds > max_seconds
  AMOUNT_OVER_5000   total_amount > max_usd
  INCONSISTENT_TOTAL total_amount + tolerance_usd < fare + tip + coalesce(tolls, 0)
  INVALID_PASSENGER  passenger_count < min_count hoặc > max_count
Các mức là hằng số trong code, không nhận giá trị từ người dùng nên ghép vào SQL an toàn.
"""

LEVELS = {
    "max_miles": {
        "expr": 'f."TripDistanceMiles"', "op": ">",
        "levels": [10, 20, 30, 50, 75, 100, 125, 150, 200, 250, 300, 500, 1000],
    },
    "max_seconds": {
        "expr": 'f."TripDurationSeconds"', "op": ">",
        "levels": [h * 3600 for h in (1, 2, 3, 4, 6, 8, 10, 12, 16, 20, 24, 36, 48, 72)],
    },
    "max_usd": {
        "expr": 'f."TotalAmount"', "op": ">",
        "levels": [100, 200, 300, 500, 750, 1000, 1500, 2000, 3000, 5000, 7500, 10000, 20000],
    },
    "tolerance_usd": {
        "expr": '(f."FareAmount" + f."TipAmount" + coalesce(f."TollsAmount", 0) - f."TotalAmount")', "op": ">",
        "levels": [0, 0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5],
    },
    "min_count": {"expr": 'f."PassengerCount"', "op": "<", "levels": [1, 2, 3, 4, 5, 6]},
    "max_count": {"expr": 'f."PassengerCount"', "op": ">", "levels": [4, 5, 6, 7, 8, 9, 10, 12]},
}

FILE_YEAR = "substring(m.file_name from 'yellow_tripdata_([0-9]{4})')::int"


def levels_sql() -> str:
    cols = []
    for key, d in LEVELS.items():
        for i, lv in enumerate(d["levels"]):
            cols.append(f'count(*) FILTER (WHERE {d["expr"]} {d["op"]} {lv}) AS "{key}_{i}"')
    return (f"SELECT {FILE_YEAR} AS file_year,\n       " + ",\n       ".join(cols)
            + '\nFROM dds."FactTaxiTrip" f JOIN meta.file_manifest m ON m.file_id = f."SourceFileID"\nGROUP BY 1')


def levels_from_rows(rows: list[dict]) -> dict:
    """[{file_year, max_miles_0, ...}] -> {param: {"levels": [...], "years": {năm: [số chuyến theo mức]}}}."""
    out = {key: {"levels": d["levels"], "years": {}} for key, d in LEVELS.items()}
    for r in rows:
        for key, d in LEVELS.items():
            out[key]["years"][str(r["file_year"])] = [int(r[f"{key}_{i}"]) for i in range(len(d["levels"]))]
    return out
