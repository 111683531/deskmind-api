from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.security import get_current_user
from app.db import get_db
from app.models.audit import AuditLog
from app.models.knowledge import KnowledgeChunk, KnowledgeDoc
from app.models.ticket import Ticket
from app.models.usage import UsageLog
from app.models.user import User

router = APIRouter(prefix="/api/v1/dashboard", tags=["数据看板"])


@router.get("/stats")
async def get_dashboard_stats(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    total_tickets = (await db.execute(select(func.count(Ticket.id)))).scalar_one()
    open_tickets = (
        await db.execute(select(func.count(Ticket.id)).where(Ticket.status == "open"))
    ).scalar_one()
    in_progress_tickets = (
        await db.execute(select(func.count(Ticket.id)).where(Ticket.status == "in_progress"))
    ).scalar_one()
    waiting_tickets = (
        await db.execute(select(func.count(Ticket.id)).where(Ticket.status == "waiting_confirm"))
    ).scalar_one()
    closed_tickets = (
        await db.execute(select(func.count(Ticket.id)).where(Ticket.status == "closed"))
    ).scalar_one()

    # 计算已处理/已关闭工单的平均响应时长（分钟）
    handled = (
        await db.execute(
            select(Ticket.created_at, Ticket.updated_at).where(Ticket.status != "open")
        )
    ).all()
    if handled:
        diffs = [
            max(0.1, (u - c).total_seconds() / 60.0)
            for c, u in handled
            if c is not None and u is not None
        ]
        avg_response_min = round(sum(diffs) / len(diffs), 1) if diffs else 0.0
    else:
        avg_response_min = 0.0

    # AI 解决率（知识库命中率）与 Token 消耗统计
    total_ai_calls = (await db.execute(select(func.count(UsageLog.id)))).scalar_one()
    hit_ai_calls = (
        await db.execute(select(func.count(UsageLog.id)).where(UsageLog.hit_kb.is_(True)))
    ).scalar_one()
    ai_resolve_rate = round((hit_ai_calls / total_ai_calls) * 100, 1) if total_ai_calls > 0 else 0.0

    total_tokens = (
        await db.execute(
            select(func.coalesce(func.sum(UsageLog.prompt_tokens + UsageLog.completion_tokens), 0))
        )
    ).scalar_one()

    total_docs = (await db.execute(select(func.count(KnowledgeDoc.id)))).scalar_one()
    total_chunks = (await db.execute(select(func.count(KnowledgeChunk.id)))).scalar_one()

    recent_tickets = (
        await db.execute(select(Ticket).order_by(Ticket.id.desc()).limit(5))
    ).scalars().all()

    recent_audits = []
    if current_user.role == "admin":
        audits = (
            await db.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(10))
        ).scalars().all()
        recent_audits = [
            {
                "id": a.id,
                "actor": a.actor_username,
                "action": a.action,
                "target": a.target,
                "ip": a.ip_address,
                "createdAt": a.created_at.strftime("%Y-%m-%d %H:%M:%S") if a.created_at else "",
            }
            for a in audits
        ]

    return {
        "totalTickets": total_tickets,
        "openTickets": open_tickets,
        "inProgressTickets": in_progress_tickets,
        "waitingConfirmTickets": waiting_tickets,
        "closedTickets": closed_tickets,
        "avgResponseMinutes": avg_response_min,
        "aiResolveRate": ai_resolve_rate,
        "totalAiCalls": total_ai_calls,
        "totalTokens": int(total_tokens),
        "totalDocs": total_docs,
        "totalChunks": total_chunks,
        "recentTickets": [
            {
                "id": t.id,
                "ticketNo": t.ticket_no,
                "title": t.title,
                "customerName": t.customer_name,
                "status": t.status,
                "updatedAt": t.updated_at.strftime("%Y-%m-%d %H:%M") if t.updated_at else "",
            }
            for t in recent_tickets
        ],
        "recentAudits": recent_audits,
    }