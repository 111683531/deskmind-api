from typing import Literal, Optional
from pydantic import BaseModel, Field

TicketStatus = Literal["open", "in_progress", "waiting_confirm", "closed"]
TicketPriority = Literal["low", "medium", "high", "urgent"]


class TicketCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    customerName: str = Field(..., min_length=1, max_length=50)
    priority: TicketPriority = "medium"
    aiDraftReply: Optional[str] = None


class TicketStatusUpdate(BaseModel):
    status: TicketStatus


class TicketTakeoverPayload(BaseModel):
    finalReply: str = Field(..., min_length=2, max_length=4000, description="人工审核后的最终回复")


class TicketItem(BaseModel):
    id: int
    ticketNo: str
    title: str
    customerName: str
    status: TicketStatus
    priority: TicketPriority
    assigneeName: Optional[str] = None
    aiDraftReply: Optional[str] = None
    createdAt: str
    updatedAt: str


class PaginatedTickets(BaseModel):
    items: list[TicketItem]
    total: int
    page: int
    pageSize: int