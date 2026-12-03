import asyncio
import json
from typing import AsyncGenerator
import httpx
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.rag import hybrid_retrieve_chunks
from app.core.security import get_current_user
from app.db import get_db
from app.models.setting import ModelSetting
from app.schemas.knowledge import ChatRequest

router = APIRouter(
    prefix="/api/v1/chat",
    tags=["AI 问答"],
    dependencies=[Depends(get_current_user)],
)


def _format_citations(hits: list[dict]) -> list[dict]:
    return [
        {
            "docId": h["docId"],
            "docTitle": h["docTitle"],
            "chunkIndex": h["chunkIndex"],
            "snippet": h["snippet"],
            "score": h["score"],
        }
        for h in hits
    ]


async def mock_rag_stream(question: str, hits: list[dict]) -> AsyncGenerator[str, None]:
    yield f"data: {json.dumps({'citations': _format_citations(hits)}, ensure_ascii=False)}\n\n"

    if hits:
        top = hits[0]
        reply = (
            f"根据企业知识库《{top['docTitle']}》（片段 #{top['chunkIndex']}，pgvector 混合匹配度 {int(top['score'] * 100)}%）：\n\n"
            f"{top['fullContent']}\n\n"
            "（当前为免 Key 演示模式；前往「模型与系统配置」切换本地 Ollama 或云端 API 即可由大模型自动归纳润色。）"
        )
    else:
        reply = (
            f"在当前企业知识库中未检索到与「{question}」直接相关的片段。\n"
            "建议在左侧上传相关制度或手册，或直接转为人工工单处理。"
        )

    for ch in reply:
        yield f"data: {json.dumps({'delta': ch}, ensure_ascii=False)}\n\n"
        await asyncio.sleep(0.02)
    yield "data: [DONE]\n\n"


async def llm_rag_stream(
    setting: ModelSetting, question: str, hits: list[dict]
) -> AsyncGenerator[str, None]:
    yield f"data: {json.dumps({'citations': _format_citations(hits)}, ensure_ascii=False)}\n\n"

    context = "\n\n".join(
        f"[来源: {h['docTitle']} 片段#{h['chunkIndex']}]\n{h['fullContent']}" for h in hits
    )
    system_prompt = (
        "你是 DeskMind 企业私有化智能客服助手。请严格依据下方【知识库参考片段】回答用户问题，禁止编造未提及的价格、政策或条款；"
        "如果参考片段为空或不足以回答，请明确告知未在知识库中找到相关规定并建议转人工工单。\n\n"
        f"【知识库参考片段】\n{context if context else '（无命中片段）'}"
    )

    url = f"{setting.base_url.rstrip('/')}/chat/completions"
    headers = {"Content-Type": "application/json"}
    if setting.api_key:
        headers["Authorization"] = f"Bearer {setting.api_key}"

    body = {
        "model": setting.model_name,
        "temperature": setting.temperature,
        "stream": True,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": question},
        ],
    }

    # 调用本地 Ollama 时自动关闭系统代理，防止被 Windows 梯子拦截
    is_local = "127.0.0.1" in url or "localhost" in url
    try:
        async with httpx.AsyncClient(timeout=60.0, trust_env=not is_local) as client:
            async with client.stream("POST", url, headers=headers, json=body) as resp:
                if resp.status_code != 200:
                    err_text = (await resp.aread()).decode("utf-8", errors="ignore")
                    yield f"data: {json.dumps({'delta': f'模型接口失败({resp.status_code}): {err_text[:200]}'}, ensure_ascii=False)}\n\n"
                    yield "data: [DONE]\n\n"
                    return
                async for line in resp.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if raw == "[DONE]":
                        break
                    try:
                        chunk = json.loads(raw)
                        delta = chunk["choices"][0]["delta"].get("content", "")
                        if delta:
                            yield f"data: {json.dumps({'delta': delta}, ensure_ascii=False)}\n\n"
                    except (KeyError, IndexError, json.JSONDecodeError):
                        continue
    except Exception as e:
        yield f"data: {json.dumps({'delta': f'连接大模型失败: {e}'}, ensure_ascii=False)}\n\n"

    yield "data: [DONE]\n\n"


@router.post("/stream")
async def chat_stream(payload: ChatRequest, db: AsyncSession = Depends(get_db)):
    q = payload.question.strip()
    hits = await hybrid_retrieve_chunks(db, q, top_k=3)
    setting = await db.get(ModelSetting, 1)

    if not setting or setting.provider == "mock":
        gen = mock_rag_stream(q, hits)
    else:
        gen = llm_rag_stream(setting, q, hits)

    return StreamingResponse(
        gen,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )