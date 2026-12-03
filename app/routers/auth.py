from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.redis_client import check_login_rate_limit
from app.core.security import create_access_token, get_current_user, verify_password
from app.db import get_db
from app.models.audit import AuditLog
from app.models.user import User
from app.schemas.auth import LoginRequest, LoginResponse, UserOut

router = APIRouter(prefix="/api/v1/auth", tags=["认证鉴权"])


@router.post("/login", response_model=LoginResponse)
async def login(payload: LoginRequest, request: Request, db: AsyncSession = Depends(get_db)):
    client_ip = request.client.host if request.client else "unknown"
    await check_login_rate_limit(client_ip, limit=5, window_sec=60)

    user = (
        await db.execute(select(User).where(User.username == payload.username.strip()))
    ).scalar_one_or_none()

    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="账号或密码错误")

    db.add(
        AuditLog(
            actor_username=user.username,
            action="LOGIN_SUCCESS",
            target=f"user:{user.username}",
            ip_address=client_ip,
        )
    )
    await db.commit()

    token = create_access_token(user.id, user.username, user.role)
    return LoginResponse(
        accessToken=token,
        user=UserOut(
            id=user.id,
            username=user.username,
            email=user.email,
            role=user.role,  # type: ignore[arg-type]
        ),
    )


@router.get("/me", response_model=UserOut)
async def get_me(current_user: User = Depends(get_current_user)):
    return UserOut(
        id=current_user.id,
        username=current_user.username,
        email=current_user.email,
        role=current_user.role,  # type: ignore[arg-type]
    )