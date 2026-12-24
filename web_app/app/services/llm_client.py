"""Optional LLM adapter (Gemini / OpenAI-compatible) with automatic safe fallback."""
import re
from typing import Any

import httpx

from app.config import settings
from app.services.schema_context import SCHEMA_CONTEXT

SQL_FENCE = re.compile(r"```(?:sql)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def _extract_sql(text: str) -> str:
    match = SQL_FENCE.search(text or "")
    if match:
        return match.group(1).strip()
    return (text or "").strip()


async def generate_sql_with_llm(question: str) -> dict[str, Any]:
    """Ask the configured LLM provider to generate a single read-only PostgreSQL query.

    Raises RuntimeError if LLM is disabled or unreachable so the caller falls back cleanly.
    """
    if not settings.llm_enabled:
        raise RuntimeError("LLM_DISABLED")

    provider = settings.resolved_provider
    model = settings.resolved_model
    prompt = (
        f"{SCHEMA_CONTEXT}\n\n"
        f"Câu hỏi người dùng: {question}\n"
        "Chỉ trả về DUY NHẤT 1 câu SQL hợp lệ trong khối ```sql ... ```, không giải thích thêm."
    )

    async with httpx.AsyncClient(timeout=settings.llm_timeout_seconds) as client:
        if provider == "gemini":
            url = settings.llm_base_url or (
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            )
            resp = await client.post(
                url,
                params={"key": settings.llm_api_key},
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": 0.0, "maxOutputTokens": 600},
                },
            )
            resp.raise_for_status()
            data = resp.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            return {"sql": _extract_sql(text), "provider": f"gemini:{model}"}

        base = (settings.llm_base_url or "https://api.openai.com/v1").rstrip("/")
        resp = await client.post(
            f"{base}/chat/completions",
            headers={"Authorization": f"Bearer {settings.llm_api_key}"},
            json={
                "model": model,
                "temperature": 0.0,
                "max_tokens": 600,
                "messages": [
                    {"role": "system", "content": SCHEMA_CONTEXT},
                    {"role": "user", "content": question},
                ],
            },
        )
        resp.raise_for_status()
        data = resp.json()
        text = data["choices"][0]["message"]["content"]
        return {"sql": _extract_sql(text), "provider": f"openai:{model}"}
