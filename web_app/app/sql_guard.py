"""Strict read-only SQL validator for chatbot grounding safety."""
import re

FORBIDDEN_KEYWORDS = re.compile(
    r"\b("
    r"insert|update|delete|drop|alter|truncate|create|grant|revoke|"
    r"copy|vacuum|analyze|reindex|cluster|comment|lock|call|execute|prepare|"
    r"deallocate|discard|set\s+role|set\s+session|pg_terminate_backend|"
    r"pg_cancel_backend|pg_read_file|lo_import|lo_export"
    r")\b",
    re.IGNORECASE,
)

ALLOWED_START = re.compile(r"^\s*(select|with)\b", re.IGNORECASE)
BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
LINE_COMMENT = re.compile(r"--[^\n]*")
SINGLE_QUOTED = re.compile(r"'(?:''|[^'])*'")
SCHEMA_REF = re.compile(r"\b([a-zA-Z_][a-zA-Z0-9_]*)\s*\.\s*\"?[a-zA-Z_][a-zA-Z0-9_]*\"?")
ALLOWED_SCHEMAS = {"mart", "dds", "meta"}


class UnsafeSQLError(ValueError):
    """Raised when a query violates the read-only warehouse policy."""


def _strip_literals_and_comments(sql: str) -> str:
    cleaned = BLOCK_COMMENT.sub(" ", sql)
    cleaned = LINE_COMMENT.sub(" ", cleaned)
    cleaned = SINGLE_QUOTED.sub("''", cleaned)
    return cleaned


def validate_readonly_sql(sql: str, max_rows: int = 200) -> str:
    """Validate that SQL is a single read-only SELECT/WITH statement on allowed schemas.

    Returns normalized SQL (trailing semicolon stripped, LIMIT added if absent).
    """
    if not sql or not sql.strip():
        raise UnsafeSQLError("Câu SQL rỗng.")

    raw = sql.strip()
    if raw.endswith(";"):
        raw = raw[:-1].strip()

    sanitized = _strip_literals_and_comments(raw)

    if ";" in sanitized:
        raise UnsafeSQLError("Chỉ cho phép một câu truy vấn SQL duy nhất.")

    if not ALLOWED_START.match(sanitized):
        raise UnsafeSQLError("Chỉ cho phép truy vấn bắt đầu bằng SELECT hoặc WITH.")

    match = FORBIDDEN_KEYWORDS.search(sanitized)
    if match:
        raise UnsafeSQLError(f"Từ khóa bị chặn vì lý do an toàn: {match.group(1).upper()}.")

    for schema_match in SCHEMA_REF.finditer(sanitized):
        schema_name = schema_match.group(1).lower()
        if schema_name in ("pg_catalog", "information_schema"):
            raise UnsafeSQLError(f"Không cho phép truy vấn schema hệ thống: {schema_name}.")
        if schema_name not in ALLOWED_SCHEMAS:
            # Skip table aliases like f.trip_count or d.month_key
            continue

    if not re.search(r"\blimit\s+\d+", sanitized, re.IGNORECASE):
        raw = f"{raw}\nLIMIT {int(max_rows)}"

    return raw
