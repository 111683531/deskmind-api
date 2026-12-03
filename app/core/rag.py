import hashlib
import io
import math
import os
import re
import docx
import httpx
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.knowledge import KnowledgeChunk, KnowledgeDoc

VECTOR_DIM = 1024


def extract_text(filename: str, raw_bytes: bytes) -> tuple[str, str]:
    lower = filename.lower()
    if lower.endswith(".pdf"):
        reader = PdfReader(io.BytesIO(raw_bytes))
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n".join(pages).strip(), "pdf"

    if lower.endswith(".docx"):
        document = docx.Document(io.BytesIO(raw_bytes))
        lines = [p.text.strip() for p in document.paragraphs if p.text.strip()]
        # 同时提取 Word 表格中的文字，防止价格表/参数表漏掉
        for table in document.tables:
            for row in table.rows:
                row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
                if row_text:
                    lines.append(row_text)
        return "\n".join(lines).strip(), "docx"

    if lower.endswith(".md"):
        return raw_bytes.decode("utf-8", errors="ignore").strip(), "md"

    if lower.endswith(".txt"):
        return raw_bytes.decode("utf-8", errors="ignore").strip(), "txt"

    raise ValueError("仅支持 .pdf / .docx / .md / .txt 文件")


def split_chunks(text: str, chunk_size: int = 350, overlap: int = 50) -> list[str]:
    clean = re.sub(r"\r\n?", "\n", text).strip()
    if not clean:
        return []
    chunks: list[str] = []
    start = 0
    step = max(chunk_size - overlap, 50)
    while start < len(clean):
        piece = clean[start : start + chunk_size].strip()
        if piece:
            chunks.append(piece)
        if start + chunk_size >= len(clean):
            break
        start += step
    return chunks


def _tokenize(text: str) -> list[str]:
    low = text.lower()
    words = re.findall(r"[a-z0-9]{2,}", low)
    zh = "".join(re.findall(r"[\u4e00-\u9fff]+", low))
    bigrams = [zh[i : i + 2] for i in range(len(zh) - 1)] if len(zh) >= 2 else list(zh)
    return words + bigrams


def local_hash_embedding(text: str, dim: int = VECTOR_DIM) -> list[float]:
    """零依赖确定性 1024 维归一化向量，直接支持 pgvector 余弦相似度检索。"""
    vec = [0.0] * dim
    for tok in _tokenize(text):
        digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "big") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign

    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [v / norm for v in vec]
    return vec


async def compute_embedding(text: str) -> list[float]:
    """如果 .env 配置了 EMBEDDING_API_URL（如 Ollama bge-m3），优先调模型；否则走本地 1024 维向量。"""
    embed_url = os.getenv("EMBEDDING_API_URL", "").strip()
    embed_model = os.getenv("EMBEDDING_MODEL", "bge-m3").strip()
    embed_key = os.getenv("EMBEDDING_API_KEY", "").strip()

    if embed_url:
        headers = {"Content-Type": "application/json"}
        if embed_key:
            headers["Authorization"] = f"Bearer {embed_key}"
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    embed_url,
                    headers=headers,
                    json={"model": embed_model, "input": text},
                )
                if resp.status_code == 200:
                    data = resp.json()
                    vec = data["data"][0]["embedding"]
                    if len(vec) == VECTOR_DIM:
                        return vec
        except Exception:
            pass

    return local_hash_embedding(text, VECTOR_DIM)
async def hybrid_retrieve_chunks(db: AsyncSession, query: str, top_k: int = 3) -> list[dict]:
    """混合检索：先用 PostgreSQL pgvector 余弦距离初筛 Top-12，再用关键词重合度加权重排 Top-3。"""
    query_vec = await compute_embedding(query)
    q_tokens = set(_tokenize(query))

    distance_col = KnowledgeChunk.embedding.cosine_distance(query_vec).label("distance")
    stmt = (
        select(KnowledgeChunk, KnowledgeDoc.title, distance_col)
        .join(KnowledgeDoc, KnowledgeChunk.doc_id == KnowledgeDoc.id)
        .where(KnowledgeChunk.embedding.is_not(None))
        .order_by(distance_col.asc())
        .limit(12)
    )
    rows = (await db.execute(stmt)).all()

    scored: list[tuple[float, dict]] = []
    for chunk, doc_title, distance in rows:
        vec_sim = max(0.0, 1.0 - float(distance))
        c_tokens = set(_tokenize(chunk.content))
        kw_sim = (len(q_tokens & c_tokens) / len(q_tokens)) if q_tokens else 0.0
        final_score = round(0.6 * vec_sim + 0.4 * kw_sim, 3)
        if final_score < 0.08:
            continue
        scored.append(
            (
                final_score,
                {
                    "docId": chunk.doc_id,
                    "docTitle": doc_title,
                    "chunkIndex": chunk.chunk_index,
                    "snippet": chunk.content[:180],
                    "fullContent": chunk.content,
                    "score": final_score,
                },
            )
        )

    scored.sort(key=lambda x: x[0], reverse=True)
    return [item for _, item in scored[:top_k]]