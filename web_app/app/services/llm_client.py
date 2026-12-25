"""Optional LLM adapter (Gemini / OpenAI-compatible) for SQL generation & grounded answer synthesis."""
import json
import re
from typing import Any

import httpx

from app.config import settings
from app.services.schema_context import SCHEMA_CONTEXT

SQL_FENCE = re.compile(r"```(?:sql)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)

GROUNDING_SYSTEM_PROMPT = (
    "Bạn là trợ lý phân tích dữ liệu BI cho dự án NYC Yellow Taxi (2021-2023). "
    "NHIỆM VỤ: Diễn giải ngắn gọn, tự nhiên, chính xác bằng tiếng Việt dựa HOÀN TOÀN vào kết quả JSON từ PostgreSQL được cung cấp. "
    "QUY TẮC BẮT BUỘC:\n"
    "1. CHỈ sử dụng các con số có trong dữ liệu JSON hoặc phép chênh lệch/% trực tiếp từ các con số đó.\n"
    "2. TUYỆT ĐỐI KHÔNG tự bịa số, không suy đoán ngoài dữ liệu.\n"
    "3. Định dạng dễ đọc (bullet ngắn gọn, in đậm số chính), giữ độ chính xác số thập phân (USD 2 chữ số, % 2 chữ số).\n"
    "4. Không lặp lại câu SQL trong phần trả lời (vì giao diện đã có panel SQL Đối Chứng riêng)."
)


def _extract_sql(text: str) -> str:
    match = SQL_FENCE.search(text or "")
    if match:
        return match.group(1).strip()
    return (text or "").strip()


async def _call_llm_text(system_prompt: str, user_prompt: str, max_tokens: int = 700) -> tuple[str, str]:
    """Call configured Gemini or OpenAI-compatible endpoint and return (text, provider_label)."""
    if not settings.llm_enabled:
        raise RuntimeError("LLM_DISABLED")

    provider = settings.resolved_provider
    model = settings.resolved_model

    async with httpx.AsyncClient(timeout=settings.llm_timeout_seconds) as client:
        if provider == "gemini":
            url = settings.llm_base_url or (
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            )
            resp = await client.post(
                url,
                params={"key": settings.llm_api_key},
                json={
                    "systemInstruction": {"parts": [{"text": system_prompt}]},
                    "contents": [{"parts": [{"text": user_prompt}]}],
                    "generationConfig": {"temperature": 0.0, "maxOutputTokens": max_tokens},
                },
            )
            resp.raise_for_status()
            data = resp.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            return text.strip(), f"gemini:{model}"

        base = (settings.llm_base_url or "https://api.openai.com/v1").rstrip("/")
        resp = await client.post(
            f"{base}/chat/completions",
            headers={"Authorization": f"Bearer {settings.llm_api_key}"},
            json={
                "model": model,
                "temperature": 0.0,
                "max_tokens": max_tokens,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            },
        )
        resp.raise_for_status()
        data = resp.json()
        text = data["choices"][0]["message"]["content"]
        return text.strip(), f"openai:{model}"


async def generate_sql_with_llm(question: str) -> dict[str, Any]:
    """Ask the configured LLM provider to generate a single read-only PostgreSQL query."""
    user_prompt = (
        f"Câu hỏi người dùng: {question}\n"
        "Chỉ trả về DUY NHẤT 1 câu SQL hợp lệ trong khối ```sql ... ```, không giải thích thêm."
    )
    text, provider_label = await _call_llm_text(SCHEMA_CONTEXT, user_prompt, max_tokens=600)
    return {"sql": _extract_sql(text), "provider": provider_label}


async def synthesize_answer_with_llm(
    question: str,
    title: str,
    sql: str,
    rows: list[dict[str, Any]],
) -> dict[str, str]:
    """Ask the LLM to explain real DB query rows naturally in Vietnamese (100% grounded)."""
    sample_rows = rows[:25]
    data_json = json.dumps(sample_rows, ensure_ascii=False, indent=2)
    user_prompt = (
        f"Câu hỏi người dùng: {question}\n"
        f"Tiêu đề truy vấn: {title}\n"
        f"Tổng số dòng trả về: {len(rows)} (hiển thị tối đa {len(sample_rows)} dòng):\n"
        f"```json\n{data_json}\n```\n"
        f"Ngữ cảnh SQL đã chạy:\n```sql\n{sql}\n```\n"
        "Hãy trả lời trực tiếp câu hỏi bằng tiếng Việt tự nhiên, súc tích, chỉ dựa trên số liệu JSON trên."
    )
    text, provider_label = await _call_llm_text(GROUNDING_SYSTEM_PROMPT, user_prompt, max_tokens=700)
    return {"answer": text, "provider": provider_label}
