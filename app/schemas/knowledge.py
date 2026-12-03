from typing import Literal, Optional
from pydantic import BaseModel, Field


class ModelSettingSchema(BaseModel):
    provider: Literal["mock", "openai_compatible", "ollama"] = "mock"
    baseUrl: str = "http://127.0.0.1:11434/v1"
    modelName: str = "qwen2.5:1.5b"
    apiKey: Optional[str] = ""
    temperature: float = Field(default=0.3, ge=0.0, le=2.0)
    webhookUrl: Optional[str] = ""


class KbDocOut(BaseModel):
    id: int
    title: str
    fileType: str
    fileSizeKb: int
    chunkCount: int
    status: str
    uploadedBy: str
    createdAt: str


class DocCitation(BaseModel):
    docId: int
    docTitle: str
    chunkIndex: int
    snippet: str
    score: float


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)