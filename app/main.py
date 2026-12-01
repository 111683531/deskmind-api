from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.routers.tickets import router as tickets_router

app = FastAPI(title="DeskMind API", version="0.1.0")

# 允许第 1 周的 Vite 前端（localhost:5173）跨域调用
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(tickets_router)


@app.get("/health", tags=["系统"])
async def health_check():
    return {"status": "ok"}