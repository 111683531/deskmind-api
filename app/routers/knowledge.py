from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.rag import compute_embedding, extract_text, split_chunks
from app.core.security import get_current_user, require_roles
from app.db import get_db
from app.models.knowledge import KnowledgeChunk, KnowledgeDoc
from app.models.user import User
from app.schemas.knowledge import KbDocOut

router = APIRouter(
    prefix="/api/v1/knowledge",
    tags=["企业知识库"],
    dependencies=[Depends(get_current_user)],
)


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


@router.post("/upload", status_code=201)
async def upload_doc(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    filename = file.filename or "untitled.txt"
    raw = await file.read()
    if len(raw) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="单个文件不能超过 5MB")

    try:
        text, file_type = extract_text(filename, raw)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    pieces = split_chunks(text)
    if not pieces:
        raise HTTPException(status_code=400, detail="未从文件中提取到有效文本内容")

    doc = KnowledgeDoc(
        title=filename,
        file_type=file_type,
        file_size_kb=max(1, len(raw) // 1024),
        chunk_count=len(pieces),
        status="ready",
        uploaded_by=current_user.username,
    )
    db.add(doc)
    await db.flush()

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

    await db.commit()
    await db.refresh(doc)
    return {
        "id": doc.id,
        "title": doc.title,
        "fileType": doc.file_type,
        "chunkCount": doc.chunk_count,
        "status": doc.status,
    }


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
        {
            "id": c.id,
            "chunkIndex": c.chunk_index,
            "content": c.content,
            "hasEmbedding": c.embedding is not None,
        }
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