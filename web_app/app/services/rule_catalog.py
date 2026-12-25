"""Static metadata for the DQ Rule & KPI page (labels only; the source of truth stays in meta.*)."""

GROUP_VN = {"time": "Thời gian", "distance": "Cự ly", "amount": "Số tiền", "attribute": "Thuộc tính"}
GROUP_FLAG = {
    "time": "IsTimeUsable",
    "distance": "IsDistanceUsable",
    "amount": "IsAmountUsable",
    "attribute": "AttributeQualityFlags",
}
GROUP_ORDER = ["time", "distance", "amount", "attribute"]

# Chiều chất lượng (theo Microsoft Purview / Google Dataplex). Chỉ để hiển thị, DB chưa có cột này.
DIM_VN = {"C": "Đầy đủ", "V": "Hợp lệ", "A": "Hợp lý", "N": "Nhất quán", "P": "Chính xác"}
RULE_DIM = {
    "MISSING_TIME": "C", "DATE_OUT_OF_DOMAIN": "V", "TIME_REVERSED": "N", "DURATION_OVER_24H": "A",
    "MISSING_DISTANCE": "C", "NEGATIVE_DISTANCE": "A", "ZERO_DISTANCE": "A", "DISTANCE_OUTLIER": "A",
    "MISSING_TOTAL_AMOUNT": "C", "MISSING_FARE_AMOUNT": "C", "MISSING_TIP_AMOUNT": "C",
    "NEGATIVE_TOTAL_AMOUNT": "A", "ZERO_TOTAL_AMOUNT": "A", "NEGATIVE_FARE": "A", "NEGATIVE_TIP": "A",
    "AMOUNT_OVER_5000": "A", "INCONSISTENT_TOTAL": "N",
    "MISSING_PASSENGER_COUNT": "C", "INVALID_PASSENGER_COUNT": "V", "MISSING_VENDOR": "C",
    "UNMAPPED_VENDOR": "V", "MISSING_RATE_CODE": "C", "UNMAPPED_RATE_CODE": "V",
    "MISSING_STORE_AND_FWD_FLAG": "C", "INVALID_STORE_AND_FWD_FLAG": "V", "MONEY_ROUNDED": "P",
}

# Rule không được tắt: meta.dq_date_window và phiên bản của file đọc từ rule này
# (dbt test assert_dq_rule_config_ready chặn LOCKED_RULE_INACTIVE).
LOCKED_RULES = {"DATE_OUT_OF_DOMAIN": "Không tắt được: pipeline dừng nếu thiếu rule này."}

# Chỉ các ngưỡng số này được sửa trên web; meta.up01_valid_params kiểm tra lần cuối trong DB.
# [nhãn, đơn vị, số nguyên?]
EDITABLE_PARAMS = {
    "max_seconds": ["Tối đa", "giây", True],
    "max_miles": ["Tối đa", "dặm", False],
    "max_usd": ["Tối đa", "USD", False],
    "tolerance_usd": ["Sai số", "USD", False],
    "min_count": ["Từ", "khách", True],
    "max_count": ["Đến", "khách", True],
}

# KPI bị ảnh hưởng khi rule của nhóm bắt được lỗi (nhóm attribute chỉ cảnh báo, không loại chuyến).
GROUP_KPIS = {
    "time": ["AVG_DURATION", "AVG_SPEED", "DQ_ISSUE_RATE"],
    "distance": ["AVG_DISTANCE", "AVG_SPEED", "DQ_ISSUE_RATE"],
    "amount": ["REVENUE_USABLE", "AVG_FARE", "TIP_RATE", "DQ_ISSUE_RATE"],
    "attribute": [],
}

KPI_OPS = [">", ">=", "<", "<="]

# Nhóm KPI cho bộ lọc ở tab KPI (chỉ để hiển thị).
KPI_GROUP_VN = {"volume": "Quy mô và doanh thu", "price": "Giá và tip", "trip": "Đặc điểm chuyến",
                "quality": "Chất lượng"}
KPI_GROUP = {
    "TRIPS_GROSS": "volume", "REVENUE_GROSS": "volume", "REVENUE_USABLE": "volume",
    "AVG_FARE": "price", "TIP_RATE": "price",
    "AVG_DISTANCE": "trip", "AVG_DURATION": "trip", "AVG_SPEED": "trip", "AVG_PASSENGERS": "trip",
    "DQ_ISSUE_RATE": "quality",
}
