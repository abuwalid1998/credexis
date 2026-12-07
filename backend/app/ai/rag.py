"""Retrieval-Augmented Generation over the bank's credit policy knowledge base."""
from __future__ import annotations

import logging
import re
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.embeddings import get_embedder
from app.models import KnowledgeChunk, KnowledgeDocument
from app.services.settings_service import get_setting
from app.services.storage import get_storage
from app.services.text_extract import extract_text

log = logging.getLogger(__name__)

_MD_HEADING = re.compile(r"^\s*#{1,6}\s+\S")
_WORD_HEADING = re.compile(r"^\s*(section|article|chapter|part)\s+[\w.\-]+", re.I)
_NUM_HEADING = re.compile(r"^\s*\d+(?:\.\d+)*[.)]?\s+[A-Z][^.:;%]{2,70}$")


def _is_heading(line: str) -> bool:
    line = line.strip()
    if not line or len(line) > 110:
        return False
    if _MD_HEADING.match(line) or _WORD_HEADING.match(line):
        return True
    return bool(_NUM_HEADING.match(line)) and len(line.split()) <= 9 and not line.endswith(".")


def chunk_text(text: str, size: int = 1400, overlap: int = 200) -> list[dict[str, str]]:
    """Heading-aware chunking. Paragraphs are packed under their latest heading up to
    ``size`` characters; a new heading starts a new chunk; long sections overlap by
    ``overlap`` characters so clauses are never cut without context."""
    chunks: list[dict[str, str]] = []
    heading = ""
    buf = ""
    has_body = False

    def flush(carry: bool):
        nonlocal buf, has_body
        if buf.strip() and has_body:
            chunks.append({"heading": heading[:480], "content": buf.strip()})
        tail = buf[-overlap:] if carry and overlap and len(buf) > overlap else ""
        buf = tail[tail.find(" ") + 1:] if tail else ""
        has_body = bool(buf)

    paragraphs = re.split(r"\n\s*\n|\n(?=\s*#{1,6}\s)", text or "")
    for para in paragraphs:
        para = re.sub(r"[ \t]+", " ", para).strip()
        if not para:
            continue
        first_line, _, rest = para.partition("\n")
        if _is_heading(first_line):
            flush(carry=False)
            heading = first_line.lstrip("# ").strip()
            buf = first_line.lstrip("# ").strip()
            para = rest.strip()
            if not para:
                continue
        while len(para) > size:
            cut = para.rfind(". ", 0, size)
            cut = cut + 1 if cut > size * 0.5 else size
            buf += ("\n" if buf else "") + para[:cut]
            has_body = True
            flush(carry=True)
            para = para[cut:].strip()
        if has_body and len(buf) + len(para) > size:
            flush(carry=True)
        buf += ("\n" if buf else "") + para
        has_body = True
    flush(carry=False)
    return chunks


def index_document(db: Session, doc_id: int) -> KnowledgeDocument:
    doc = db.get(KnowledgeDocument, doc_id)
    if doc is None:
        raise ValueError("Document not found")
    try:
        cfg = get_setting(db, "rag")
        data = get_storage(db).get(doc.storage_key)
        text = extract_text(doc.filename, data)
        if not text.strip():
            raise ValueError("No extractable text found (scanned PDFs need OCR before upload)")
        pieces = chunk_text(text, int(cfg["chunk_size"]), int(cfg["chunk_overlap"]))
        embedder = get_embedder(db)
        vectors = embedder.embed([f"{p['heading']}\n{p['content']}" for p in pieces])
        for old in list(doc.chunks):
            db.delete(old)
        db.flush()
        for i, (piece, vec) in enumerate(zip(pieces, vectors)):
            db.add(KnowledgeChunk(document_id=doc.id, chunk_index=i, heading=piece["heading"] or None,
                                  content=piece["content"], embedding=vec, embedding_model=embedder.model_name,
                                  embedding_dim=len(vec)))
        doc.status, doc.error, doc.chunk_count, doc.embedding_model = "INDEXED", None, len(pieces), embedder.model_name
    except Exception as exc:  # noqa: BLE001
        log.exception("Indexing failed for knowledge document %s", doc_id)
        doc.status, doc.error = "FAILED", str(exc)[:2000]
    db.commit()
    return doc


def _eligible_document_ids(db: Session, product_code: str | None) -> dict[int, KnowledgeDocument]:
    docs = db.scalars(select(KnowledgeDocument).where(KnowledgeDocument.is_active.is_(True),
                                                      KnowledgeDocument.status == "INDEXED")).all()
    out = {}
    for d in docs:
        if d.scope == "GLOBAL" or product_code is None or product_code in (d.product_codes or []):
            out[d.id] = d
    return out


def search(db: Session, query: str, product_code: str | None = None, top_k: int | None = None) -> list[dict[str, Any]]:
    cfg = get_setting(db, "rag")
    top_k = int(top_k or cfg["top_k"])
    docs = _eligible_document_ids(db, product_code)
    if not docs or not query.strip():
        return []
    embedder = get_embedder(db)
    qvec = embedder.embed([query])[0]
    base = select(KnowledgeChunk).where(KnowledgeChunk.document_id.in_(list(docs)),
                                        KnowledgeChunk.embedding_model == embedder.model_name,
                                        KnowledgeChunk.embedding_dim == len(qvec))
    scored: list[tuple[float, KnowledgeChunk]] = []
    if db.bind.dialect.name == "postgresql":
        # The column is wrapped in a dialect-switching TypeDecorator, which hides pgvector's
        # comparator methods, so apply the cosine-distance operator explicitly.
        from pgvector.sqlalchemy import Vector
        from sqlalchemy import Float, literal

        dist = KnowledgeChunk.embedding.op("<=>", return_type=Float)(literal(qvec, type_=Vector()))
        rows = db.execute(base.add_columns(dist.label("d")).order_by(dist).limit(top_k * 3)).all()
        scored = [(1 - float(d), c) for c, d in rows]
    else:
        chunks = db.scalars(base).all()
        if chunks:
            mat = np.array([c.embedding for c in chunks], dtype=np.float32)
            sims = mat @ np.array(qvec, dtype=np.float32)
            scored = [(float(s), c) for s, c in zip(sims, chunks)]
    # Light lexical boost for exact keyword overlap (hybrid retrieval)
    qwords = {w for w in re.findall(r"[a-z0-9]{4,}", query.lower())}
    results = []
    for score, chunk in scored:
        overlap = len(qwords & set(re.findall(r"[a-z0-9]{4,}", chunk.content.lower()))) if qwords else 0
        final = score + 0.02 * min(overlap, 5)
        if final < float(cfg["min_score"]):
            continue
        d = docs[chunk.document_id]
        results.append({
            "ref": f"KB-{d.id}#{chunk.chunk_index}", "chunk_id": chunk.id, "document_id": d.id,
            "document_title": d.title, "version": d.version_label, "heading": chunk.heading,
            "content": chunk.content, "score": round(final, 4),
        })
    results.sort(key=lambda r: r["score"], reverse=True)
    return results[:top_k]
