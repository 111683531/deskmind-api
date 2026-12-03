from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.rag import compute_embedding, extract_text, split_chunks
from app.core.security import get_current_user, require_roles
from app.db import AsyncSessionLocal, get_db
from app.models.knowledge import KnowledgeChunk, KnowledgeDoc
from app.models.user import User
from app.schemas.knowledge import KbDocOut

router = APIRouter(
    prefix="/api/v1/knowledge",
    tags=["企业知识库"],
    dependencies=[Depends(get_current_user)],
)


async def process_doc_in_background(doc_id: int, filename: str, raw: bytes):
    """独立会话后台解析文档、切片并写入 pgvector 向量。"""
    async with AsyncSessionLocal() as db:
        doc = await db.get(KnowledgeDoc, doc_id)
        if not doc:
            return
        try:
            text, _ = extract_text(filename, raw)
            pieces = split_chunks(text)
            if not pieces:
                raise ValueError("未提取到有效文本")

            for idx, content in enumerate(pieces, start=1):
                vec = await compute_embedding(content)
                db.add(
                    KnowledgeChunk(
                        doc_id=doc.id,
                        chunk_index=idx,
                        content=content,
                        embedding=vec,
                    )
                )
            doc.chunk_count = len(pieces)
            doc.status = "ready"
            await db.commit()
            print(f"[KB Worker] 文档 #{doc_id}《{filename}》解析完成，共 {len(pieces)} 片")
        except Exception as e:
            await db.rollback()
            doc = await db.get(KnowledgeDoc, doc_id)
            if doc:
                doc.status = "failed"
                await db.commit()
            print(f"[KB Worker] 文档 #{doc_id} 解析失败: {e}")


@router.get("/docs", response_model=list[KbDocOut])
async def list_docs(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(KnowledgeDoc).order_by(KnowledgeDoc.id.desc()))).scalars().all()
    return [
        KbDocOut(
            id=d.id,
            title=d.title,
            fileType=d.file_type,
            fileSizeKb=d.file_size_kb,
            chunkCount=d.chunk_count,
            status=d.status,
            uploadedBy=d.uploaded_by,
            createdAt=d.created_at.strftime("%Y-%m-%d %H:%M") if d.created_at else "",
        )
        for d in rows
    ]


@router.post("/upload", status_code=202)
async def upload_doc(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    filename = file.filename or "untitled.txt"
    lower = filename.lower()
    if not lower.endswith((".pdf", ".docx", ".md", ".txt")):
        raise HTTPException(status_code=400, detail="仅支持 .pdf / .docx / .md / .txt 文件")

    raw = await file.read()
    if len(raw) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="单个文件不能超过 5MB")

    file_type = lower.rsplit(".", 1)[-1]
    doc = KnowledgeDoc(
        title=filename,
        file_type=file_type,
        file_size_kb=max(1, len(raw) // 1024),
        chunk_count=0,
        status="indexing",
        uploaded_by=current_user.username,
    )
    db.add(doc)
    await db.commit()
    await db.refresh(doc)

    # 提交给 FastAPI 后台任务，HTTP 接口立刻返回 202
    background_tasks.add_task(process_doc_in_background, doc.id, filename, raw)
    return {"id": doc.id, "title": doc.title, "chunkCount": 0, "status": "indexing"}


@router.get("/docs/{doc_id}/chunks")
async def list_doc_chunks(doc_id: int, db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(
            select(KnowledgeChunk)
            .where(KnowledgeChunk.doc_id == doc_id)
            .order_by(KnowledgeChunk.chunk_index.asc())
        )
    ).scalars().all()
    return [
        {"id": c.id, "chunkIndex": c.chunk_index, "content": c.content, "hasEmbedding": c.embedding is not None}
        for c in rows
    ]


@router.delete("/docs/{doc_id}", status_code=204)
async def delete_doc(
    doc_id: int,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_roles("admin")),
):
    doc = await db.get(KnowledgeDoc, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在")
    await db.delete(doc)
    await db.commit()