from datetime import datetime
from app.models.audit import AuditLog
from app.core.security import get_current_user, require_roles
from typing import Optional
from fastapi import APIRouter, Request, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.db import get_db
from app.models.ticket import Ticket
from app.schemas.ticket import (
    PaginatedTickets,
    TicketCreate,
    TicketItem,
    TicketStatus,
    TicketStatusUpdate,
)

router = APIRouter(
    prefix="/api/v1/tickets",
    tags=["智能工单"],
    dependencies=[Depends(get_current_user)],
)


def to_schema(t: Ticket) -> TicketItem:
    return TicketItem(
        id=t.id,
        ticketNo=t.ticket_no,
        title=t.title,
        customerName=t.customer_name,
        status=t.status,  # type: ignore[arg-type]
        priority=t.priority,  # type: ignore[arg-type]
        assigneeName=t.assignee_name,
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
async def create_ticket(payload: TicketCreate, db: AsyncSession = Depends(get_db)):
    now_tag = datetime.now().strftime("%Y%m%d%H%M%S")
    ticket = Ticket(
        ticket_no=f"TK-{now_tag}",
        title=payload.title.strip(),
        customer_name=payload.customerName.strip(),
        status="open",
        priority=payload.priority,
    )
    db.add(ticket)
    await db.commit()
    await db.refresh(ticket)
    return to_schema(ticket)


@router.patch("/{ticket_id}/status", response_model=TicketItem)
async def update_ticket_status(
    ticket_id: int,
    payload: TicketStatusUpdate,
    db: AsyncSession = Depends(get_db),
):
    ticket = await db.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="工单不存在")

    ticket.status = payload.status
    await db.commit()
    await db.refresh(ticket)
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

    client_ip = request.client.host if request.client else "unknown"
    db.add(
        AuditLog(
            actor_username=admin.username,
            action="TICKET_DELETE",
            target=f"ticket:{ticket.ticket_no}",
            ip_address=client_ip,
        )
    )
    await db.delete(ticket)
    await db.commit()