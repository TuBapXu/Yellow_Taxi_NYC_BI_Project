"""Chatbox API endpoints (standard JSON + realtime SSE streaming)."""
import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.services.chat_orchestrator import run_grounded_chat, stream_grounded_chat
from app.services.sql_catalog import EXAMPLE_QUESTIONS
from app.sql_guard import UnsafeSQLError

router = APIRouter(prefix="/api/chat", tags=["chat"])


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=500)
    force_offline: bool = False


@router.get("/examples")
async def get_examples():
    return {"examples": EXAMPLE_QUESTIONS}


@router.post("")
async def post_chat(body: ChatRequest):
    try:
        return await run_grounded_chat(body.question, force_offline=body.force_offline)
    except UnsafeSQLError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"DB query failed: {exc}") from exc


@router.post("/stream")
async def stream_chat(body: ChatRequest):
    async def event_gen():
        async for evt in stream_grounded_chat(body.question, force_offline=body.force_offline):
            payload = json.dumps(evt["data"], ensure_ascii=False)
            yield f"event: {evt['event']}\ndata: {payload}\n\n"

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
