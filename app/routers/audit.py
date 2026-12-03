from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.security import require_roles
from app.db import get_db
from app.models.audit import AuditLog

router = APIRouter(
    prefix="/api/v1/audit-logs",
    tags=["审计日志"],
    dependencies=[Depends(require_roles("admin"))],
)


@router.get("")
async def list_audit_logs(
    limit: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit))
    ).scalars().all()
    return [
        {
            "id": r.id,
            "actor": r.actor_username,
            "action": r.action,
            "target": r.target,
            "ip": r.ip_address,
            "createdAt": r.created_at.strftime("%Y-%m-%d %H:%M:%S") if r.created_at else "",
        }
        for r in rows
    ]