from datetime import datetime
from typing import Optional
import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.rag import hybrid_retrieve_chunks
from app.core.security import get_current_user, require_roles
from app.core.webhook import send_webhook_alert
from app.db import get_db
from app.models.audit import AuditLog
from app.models.setting import ModelSetting
from app.models.ticket import Ticket
from app.models.user import User
from app.schemas.ticket import (
    PaginatedTickets,
    TicketCreate,
    TicketItem,
    TicketStatus,
    TicketStatusUpdate,
    TicketTakeoverPayload,
)

router = APIRouter(
    prefix="/api/v1/tickets",
    tags=["智能工单"],
    dependencies=[Depends(get_current_user)],
)

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "open": {"in_progress", "closed"},
    "in_progress": {"waiting_confirm", "closed"},
    "waiting_confirm": {"in_progress", "closed"},
    "closed": set(),
}


def to_schema(t: Ticket) -> TicketItem:
    return TicketItem(
        id=t.id,
        ticketNo=t.ticket_no,
        title=t.title,
        customerName=t.customer_name,
        status=t.status,  # type: ignore[arg-type]
        priority=t.priority,  # type: ignore[arg-type]
        assigneeName=t.assignee_name,
        aiDraftReply=t.ai_draft_reply,
        createdAt=t.created_at.strftime("%Y-%m-%d %H:%M") if t.created_at else "",
        updatedAt=t.updated_at.strftime("%Y-%m-%d %H:%M") if t.updated_at else "",
    )


@router.get("", response_model=PaginatedTickets)
async def list_tickets(
    keyword: Optional[str] = Query(default=None),
    status: Optional[TicketStatus] = Query(default=None),
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=10, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Ticket)
    if status:
        stmt = stmt.where(Ticket.status == status)
    if keyword and keyword.strip():
        like = f"%{keyword.strip()}%"
        stmt = stmt.where(
            or_(
                Ticket.title.ilike(like),
                Ticket.ticket_no.ilike(like),
                Ticket.customer_name.ilike(like),
            )
        )

    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (
        await db.execute(
            stmt.order_by(Ticket.id.desc()).offset((page - 1) * pageSize).limit(pageSize)
        )
    ).scalars().all()

    return PaginatedTickets(
        items=[to_schema(r) for r in rows],
        total=total,
        page=page,
        pageSize=pageSize,
    )


@router.post("", response_model=TicketItem, status_code=201)
async def create_ticket(
    payload: TicketCreate,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    now_tag = datetime.now().strftime("%Y%m%d%H%M%S")
    ticket = Ticket(
        ticket_no=f"TK-{now_tag}",
        title=payload.title.strip(),
        customer_name=payload.customerName.strip(),
        status="open",
        priority=payload.priority,
        ai_draft_reply=payload.aiDraftReply,
    )
    db.add(ticket)
    await db.commit()
    await db.refresh(ticket)

    # 改动 1：高优先级/紧急工单自动触发后台 Webhook 告警
    if ticket.priority in ("high", "urgent"):
        background_tasks.add_task(
            send_webhook_alert,
            f"高优工单告警（{ticket.priority}）",
            f"- 单号：{ticket.ticket_no}\n- 客户：{ticket.customer_name}\n- 问题：{ticket.title}",
        )

    return to_schema(ticket)


@router.patch("/{ticket_id}/status", response_model=TicketItem)
async def update_ticket_status(
    ticket_id: int,
    payload: TicketStatusUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ticket = await db.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="工单不存在")

    allowed = ALLOWED_TRANSITIONS.get(ticket.status, set())
    if payload.status not in allowed:
        raise HTTPException(
            status_code=400,
            detail=f"非法状态流转：不能从 {ticket.status} 直接改为 {payload.status}",
        )

    old_status = ticket.status
    ticket.status = payload.status
    if payload.status == "in_progress" and not ticket.assignee_name:
        ticket.assignee_name = current_user.username

    db.add(
        AuditLog(
            actor_username=current_user.username,
            action="TICKET_STATUS_CHANGE",
            target=f"{ticket.ticket_no}:{old_status}->{payload.status}",
            ip_address=request.client.host if request.client else "unknown",
        )
    )
    await db.commit()
    await db.refresh(ticket)
    return to_schema(ticket)


@router.post("/{ticket_id}/ai-draft", response_model=TicketItem)
async def generate_ai_draft(ticket_id: int, db: AsyncSession = Depends(get_db)):
    ticket = await db.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="工单不存在")

    hits = await hybrid_retrieve_chunks(db, ticket.title, top_k=2)
    setting = await db.get(ModelSetting, 1)

    if not setting or setting.provider == "mock":
        if hits:
            draft = (
                f"您好 {ticket.customer_name}，关于您反馈的「{ticket.title}」，"
                f"参考企业知识库《{hits[0]['docTitle']}》相关说明：\n\n"
                f"{hits[0]['fullContent']}\n\n"
                "请确认以上方案是否解决了您的问题，如有需要随时告知。"
            )
        else:
            draft = (
                f"您好 {ticket.customer_name}，已收到您反馈的「{ticket.title}」。"
                "当前知识库暂无完全匹配条款，已由客服专员人工跟进核实，预计 2 小时内答复。"
            )
    else:
        context = "\n\n".join(f"[{h['docTitle']}] {h['fullContent']}" for h in hits)
        url = f"{setting.base_url.rstrip('/')}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if setting.api_key:
            headers["Authorization"] = f"Bearer {setting.api_key}"
        is_local = "127.0.0.1" in url or "localhost" in url
        try:
            async with httpx.AsyncClient(timeout=45.0, trust_env=not is_local) as client:
                resp = await client.post(
                    url,
                    headers=headers,
                    json={
                        "model": setting.model_name,
                        "temperature": 0.3,
                        "messages": [
                            {
                                "role": "system",
                                "content": f"你是企业客服助手，请严格依据参考资料为客户草拟礼貌、简洁的工单回复。\n参考资料：\n{context or '无'}",
                            },
                            {"role": "user", "content": f"客户：{ticket.customer_name}\n问题：{ticket.title}"},
                        ],
                    },
                )
                resp.raise_for_status()
                draft = resp.json()["choices"][0]["message"]["content"].strip()
        except Exception as e:
            draft = f"调用模型草拟失败（{e}），请人工填写回复。"

    ticket.ai_draft_reply = draft
    await db.commit()
    await db.refresh(ticket)
    return to_schema(ticket)


@router.post("/{ticket_id}/takeover", response_model=TicketItem)
async def human_takeover(
    ticket_id: int,
    payload: TicketTakeoverPayload,
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ticket = await db.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="工单不存在")
    if ticket.status == "closed":
        raise HTTPException(status_code=400, detail="已关闭工单无法再接管")

    ticket.assignee_name = current_user.username
    ticket.ai_draft_reply = payload.finalReply.strip()
    ticket.status = "waiting_confirm"

    db.add(
        AuditLog(
            actor_username=current_user.username,
            action="TICKET_TAKEOVER",
            target=f"ticket:{ticket.ticket_no}",
            ip_address=request.client.host if request.client else "unknown",
        )
    )
    await db.commit()
    await db.refresh(ticket)

    # 改动 2：人工接管审核完成后，异步推送 Webhook 通知
    background_tasks.add_task(
        send_webhook_alert,
        f"工单人工接管完成（{ticket.ticket_no}）",
        f"- 接管客服：{current_user.username}\n- 状态：已推进至待确认",
    )

    return to_schema(ticket)


@router.delete("/{ticket_id}", status_code=204)
async def delete_ticket(
    ticket_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin=Depends(require_roles("admin")),
):
    ticket = await db.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="工单不存在")

    db.add(
        AuditLog(
            actor_username=admin.username,
            action="TICKET_DELETE",
            target=f"ticket:{ticket.ticket_no}",
            ip_address=request.client.host if request.client else "unknown",
        )
    )
    await db.delete(ticket)
    await db.commit()