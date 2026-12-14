import asyncio
from contextlib import asynccontextmanager

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api import (
    auth,
    chat,
    conversations,
    favorites,
    feedback,
    knowledge,
    memory,
    profiles,
    recommendations,
    upload,
    wardrobe,
)
from app.agent.checkpoint import checkpointer_manager
from app.core.config import get_settings
from app.core.observability import RequestLoggingMiddleware, configure_logging
from app.db.base import SessionLocal
from app.db.migration_runner import upgrade_database
from app.services.rag import seed_knowledge


settings = get_settings()
configure_logging()


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.auto_migrate:
        await asyncio.to_thread(upgrade_database)
    await checkpointer_manager.initialize(settings.database_url)
    async with SessionLocal() as session:
        await seed_knowledge(session)
    try:
        yield
    finally:
        await checkpointer_manager.close()


app = FastAPI(title=settings.app_name, version="3.0.0", lifespan=lifespan)
app.add_middleware(RequestLoggingMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(
        {
            settings.frontend_origin,
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        }
    ),
    allow_origin_regex=(
        r"^https?://[^/]+(:\d+)?$"
        if settings.app_env == "development"
        else None
    ),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(profiles.router, prefix="/api")
app.include_router(auth.router, prefix="/api")
app.include_router(wardrobe.router, prefix="/api")
app.include_router(recommendations.router, prefix="/api")
app.include_router(feedback.router, prefix="/api")
app.include_router(knowledge.router, prefix="/api")
app.include_router(upload.router, prefix="/api")
app.include_router(chat.router, prefix="/api")
app.include_router(favorites.router, prefix="/api")
app.include_router(conversations.router, prefix="/api")
app.include_router(memory.router, prefix="/api")

upload_dir = Path(settings.upload_dir)
upload_dir.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(upload_dir)), name="uploads")


@app.get("/health")
async def health():
    return {"status": "healthy"}


@app.get("/api")
async def api_info():
    return {
        "name": settings.app_name,
        "endpoints": {
            "auth": "/api/auth/me",
            "profile": "/api/profiles/me",
            "wardrobe": "/api/wardrobe",
            "upload": "/api/upload",
            "recommendations": "/api/recommendations",
            "feedback": "/api/feedback",
            "knowledge": "/api/knowledge/seed",
            "chat": "/api/chat/recommendation",
            "favorites": "/api/favorites",
            "conversations": "/api/conversations",
            "memories": "/api/memories",
        },
    }
