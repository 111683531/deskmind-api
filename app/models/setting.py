from datetime import datetime
from typing import Optional
from sqlalchemy import DateTime, Float, String, func
from sqlalchemy.orm import Mapped, mapped_column
from app.db import Base


class ModelSetting(Base):
    __tablename__ = "model_settings"

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    provider: Mapped[str] = mapped_column(String(32), default="mock")
    base_url: Mapped[str] = mapped_column(String(255), default="http://127.0.0.1:11434/v1")
    model_name: Mapped[str] = mapped_column(String(100), default="qwen2.5:1.5b")
    api_key: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    temperature: Mapped[float] = mapped_column(Float, default=0.3)
    webhook_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )