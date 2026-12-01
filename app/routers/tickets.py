from datetime import datetime
from typing import Optional
from fastapi import APIRouter, HTTPException, Query
from app.schemas.ticket import (
    PaginatedTickets,
    TicketCreate,
    TicketItem,
    TicketStatus,
    TicketStatusUpdate,
)

router = APIRouter(prefix="/api/v1/tickets", tags=["智能工单"])

# Day 8-10 先用内存列表跑通接口；Day 11-13 替换为 PostgreSQL 数据库
_db: list[TicketItem] = [
    TicketItem(
        id=1,
        ticketNo="TK-2026-001",
        title="上传 PDF 手册后知识库一直显示 indexing",
        customerName="张工",
        status="open",
        priority="high",
        assigneeName="李客服",
        createdAt="2026-11-30 09:20",
        updatedAt="2026-11-30 09:25",
    ),
    TicketItem(
        id=2,
        ticketNo="TK-2026-002",
        title="内网 Ollama 切换 Qwen 模型后回答超时",
        customerName="王经理",
        status="in_progress",
        priority="urgent",
        assigneeName="陈技术",
        createdAt="2026-11-30 10:05",
        updatedAt="2026-11-30 10:12",
    ),
]


@router.get("", response_model=PaginatedTickets)
async def list_tickets(
    keyword: Optional[str] = Query(default=None, description="搜索工单号/标题/客户"),
    status: Optional[TicketStatus] = Query(default=None, description="按状态筛选"),
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=10, ge=1, le=100),
):
    filtered = _db
    if status:
        filtered = [t for t in filtered if t.status == status]
    if keyword and keyword.strip():
        kw = keyword.strip().lower()
        filtered = [
            t for t in filtered
            if kw in t.title.lower() or kw in t.ticketNo.lower() or kw in t.customerName.lower()
        ]

    start = (page - 1) * pageSize
    return PaginatedTickets(
        items=filtered[start : start + pageSize],
        total=len(filtered),
        page=page,
        pageSize=pageSize,
    )


@router.post("", response_model=TicketItem, status_code=201)
async def create_ticket(payload: TicketCreate):
    next_id = max((t.id for t in _db), default=0) + 1
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    item = TicketItem(
        id=next_id,
        ticketNo=f"TK-2026-{next_id:03d}",
        title=payload.title.strip(),
        customerName=payload.customerName.strip(),
        status="open",
        priority=payload.priority,
        createdAt=now,
        updatedAt=now,
    )
    _db.insert(0, item)
    return item


@router.patch("/{ticket_id}/status", response_model=TicketItem)
async def update_ticket_status(ticket_id: int, payload: TicketStatusUpdate):
    for item in _db:
        if item.id == ticket_id:
            item.status = payload.status
            item.updatedAt = datetime.now().strftime("%Y-%m-%d %H:%M")
            return item
    raise HTTPException(status_code=404, detail="工单不存在")