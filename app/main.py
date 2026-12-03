from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from app.core.security import hash_password
from app.db import AsyncSessionLocal, Base, engine
from app.models.ticket import Ticket  # noqa: F401
from app.models.user import User
from app.routers.auth import router as auth_router
from app.routers.tickets import router as tickets_router
from app.models.audit import AuditLog  # noqa: F401
from app.routers.audit import router as audit_router
from sqlalchemy import select, text
from app.models.knowledge import KnowledgeChunk, KnowledgeDoc  # noqa: F401
from app.models.setting import ModelSetting  # noqa: F401
from app.routers.knowledge import router as knowledge_router
from app.routers.settings import router as settings_router
from app.routers.chat import router as chat_router
from app.models.usage import UsageLog  # noqa: F401
from app.routers.dashboard import router as dashboard_router


async def seed_default_users():
    async with AsyncSessionLocal() as session:
        exists = (await session.execute(select(User).limit(1))).scalar_one_or_none()
        if not exists:
            session.add_all(
                [
                    User(
                        username="admin",
                        email="admin@deskmind.local",
                        password_hash=hash_password("admin123"),
                        role="admin",
                    ),
                    User(
                        username="agent",
                        email="agent@deskmind.local",
                        password_hash=hash_password("agent123"),
                        role="agent",
                    ),
                ]
            )
            await session.commit()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(text("ALTER TABLE tickets ADD COLUMN IF NOT EXISTS ai_draft_reply TEXT"))
        await conn.execute(text("ALTER TABLE model_settings ADD COLUMN IF NOT EXISTS webhook_url VARCHAR(500)"))
    await seed_default_users()
    yield


app = FastAPI(title="DeskMind API", version="0.3.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(tickets_router)
app.include_router(audit_router)
app.include_router(knowledge_router)
app.include_router(settings_router)
app.include_router(chat_router)
app.include_router(dashboard_router)

@app.get("/health", tags=["系统"])
async def health_check():
    return {"status": "ok"}