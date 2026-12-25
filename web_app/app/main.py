"""FastAPI entrypoint for the NYC Yellow Taxi BI Shared Web Hub."""
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.routers import chat_api, meta_api, pages, rules_api

BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(
    title=settings.app_title,
    version=settings.app_version,
    description="Shared Docker web hub combining grounded BI Chatbox (Song Tinh) and DQ Rule/KPI shell (Ngọc Bình).",
)

app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

app.include_router(pages.router)
app.include_router(chat_api.router)
app.include_router(meta_api.router)
app.include_router(rules_api.router)
