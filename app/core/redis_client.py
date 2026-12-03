import os
import redis.asyncio as aioredis
from fastapi import HTTPException, status

REDIS_URL = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")
redis_client = aioredis.from_url(REDIS_URL, decode_responses=True)


async def check_login_rate_limit(client_ip: str, limit: int = 5, window_sec: int = 60):
    key = f"rate:login:{client_ip}"
    count = await redis_client.incr(key)
    if count == 1:
        await redis_client.expire(key, window_sec)
    if count > limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="登录尝试过于频繁，请 1 分钟后再试",
        )