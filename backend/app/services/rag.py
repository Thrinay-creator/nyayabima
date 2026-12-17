from dataclasses import dataclass
import math
import re
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import Document, DocumentChunk
from app.services.embeddings import embed_texts, rerank_texts


@dataclass
class RetrievedChunk:
    chunk_id: UUID
    document_id: UUID
    document_type: str
    original_filename: str
    page_number: int
    section_heading: str | None
    clause_number: str | None
    extracted_text: str
    semantic_rank: int | None = None
    keyword_rank: int | None = None
    rrf_score: float = 0.0
    rerank_score: float = 0.0


def compute_rrf(
    semantic_ids: list[UUID],
    keyword_ids: list[UUID],
    k: int = 60,
) -> dict[UUID, float]:
    """Combine semantic and keyword rankings using Reciprocal Rank Fusion."""
    scores: dict[UUID, float] = {}
    for rank, cid in enumerate(semantic_ids, start=1):
        scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank)
    for rank, cid in enumerate(keyword_ids, start=1):
        scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank)
    return scores


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _keyword_overlap_score(query: str, content: str) -> float:
    q_terms = {t for t in re.findall(r"[a-z0-9]{3,}", query.lower())}
    if not q_terms:
        return 0.0
    c_lower = content.lower()
    hits = sum(1 for t in q_terms if t in c_lower)
    return hits / len(q_terms)


def hybrid_retrieve(
    db: Session,
    user_id: UUID,
    case_id: UUID,
    query: str,
    top_k: int = 8,
    candidate_pool: int = 20,
    document_type_filter: str | None = None,
    use_reranker: bool = True,
) -> list[RetrievedChunk]:
    """
    Hybrid RAG retrieval scoped to (user_id, case_id):
    1. pgvector cosine similarity (or Python cosine fallback on SQLite)
    2. PostgreSQL FTS tsvector (or keyword overlap fallback on SQLite)
    3. Reciprocal Rank Fusion (RRF)
    4. Cross-Encoder Reranking (ms-marco-MiniLM-L-6-v2)
    """
    query_vec = embed_texts([query])[0]
    dialect = db.bind.dialect.name if db.bind else "sqlite"

    chunk_map: dict[UUID, RetrievedChunk] = {}
    semantic_ids: list[UUID] = []
    keyword_ids: list[UUID] = []

    if dialect == "postgresql":
        vec_literal = "[" + ",".join(f"{float(x):.6f}" for x in query_vec) + "]"
        type_clause = "AND d.document_type = :doc_type" if document_type_filter else ""
        params: dict = {
            "uid": str(user_id),
            "cid": str(case_id),
            "qvec": vec_literal,
            "qtext": query,
            "limit": candidate_pool,
        }
        if document_type_filter:
            params["doc_type"] = document_type_filter

        sem_rows = db.execute(
            text(
                f"""
                SELECT c.chunk_id, c.document_id, d.document_type, d.original_filename,
                       c.page_number, c.section_heading, c.clause_number, c.extracted_text
                FROM document_chunks c
                JOIN documents d ON d.document_id = c.document_id
                WHERE c.user_id = CAST(:uid AS uuid) AND c.case_id = CAST(:cid AS uuid)
                  AND c.embedding IS NOT NULL
                  {type_clause}
                ORDER BY c.embedding <=> CAST(:qvec AS vector)
                LIMIT :limit
                """
            ),
            params,
        ).fetchall()

        for rank, row in enumerate(sem_rows, start=1):
            cid = UUID(str(row.chunk_id))
            semantic_ids.append(cid)
            chunk_map[cid] = RetrievedChunk(
                chunk_id=cid,
                document_id=UUID(str(row.document_id)),
                document_type=row.document_type,
                original_filename=row.original_filename,
                page_number=row.page_number,
                section_heading=row.section_heading,
                clause_number=row.clause_number,
                extracted_text=row.extracted_text,
                semantic_rank=rank,
            )

        kw_rows = db.execute(
            text(
                f"""
                SELECT c.chunk_id, c.document_id, d.document_type, d.original_filename,
                       c.page_number, c.section_heading, c.clause_number, c.extracted_text,
                       ts_rank_cd(c.search_tsv, plainto_tsquery('english', :qtext)) AS rank_score
                FROM document_chunks c
                JOIN documents d ON d.document_id = c.document_id
                WHERE c.user_id = CAST(:uid AS uuid) AND c.case_id = CAST(:cid AS uuid)
                  AND c.search_tsv @@ plainto_tsquery('english', :qtext)
                  {type_clause}
                ORDER BY rank_score DESC
                LIMIT :limit
                """
            ),
            params,
        ).fetchall()

        for rank, row in enumerate(kw_rows, start=1):
            cid = UUID(str(row.chunk_id))
            keyword_ids.append(cid)
            if cid in chunk_map:
                chunk_map[cid].keyword_rank = rank
            else:
                chunk_map[cid] = RetrievedChunk(
                    chunk_id=cid,
                    document_id=UUID(str(row.document_id)),
                    document_type=row.document_type,
                    original_filename=row.original_filename,
                    page_number=row.page_number,
                    section_heading=row.section_heading,
                    clause_number=row.clause_number,
                    extracted_text=row.extracted_text,
                    keyword_rank=rank,
                )
    else:
        q = (
            db.query(DocumentChunk, Document)
            .join(Document, Document.document_id == DocumentChunk.document_id)
            .filter(DocumentChunk.user_id == user_id, DocumentChunk.case_id == case_id)
        )
        if document_type_filter:
            q = q.filter(Document.document_type == document_type_filter)
        rows = q.all()

        sem_scored = []
        kw_scored = []
        for chunk, doc in rows:
            item = RetrievedChunk(
                chunk_id=chunk.chunk_id,
                document_id=doc.document_id,
                document_type=doc.document_type,
                original_filename=doc.original_filename,
                page_number=chunk.page_number,
                section_heading=chunk.section_heading,
                clause_number=chunk.clause_number,
                extracted_text=chunk.extracted_text,
            )
            chunk_map[chunk.chunk_id] = item
            sem_sim = _cosine_similarity(query_vec, chunk.embedding or [])
            kw_sim = _keyword_overlap_score(
                query,
                f"{chunk.section_heading or ''} {chunk.clause_number or ''} {chunk.extracted_text}",
            )
            sem_scored.append((sem_sim, chunk.chunk_id))
            if kw_sim > 0:
                kw_scored.append((kw_sim, chunk.chunk_id))

        sem_scored.sort(key=lambda x: x[0], reverse=True)
        kw_scored.sort(key=lambda x: x[0], reverse=True)

        for rank, (_, cid) in enumerate(sem_scored[:candidate_pool], start=1):
            semantic_ids.append(cid)
            chunk_map[cid].semantic_rank = rank
        for rank, (_, cid) in enumerate(kw_scored[:candidate_pool], start=1):
            keyword_ids.append(cid)
            chunk_map[cid].keyword_rank = rank

    if not chunk_map:
        return []

    rrf_scores = compute_rrf(semantic_ids, keyword_ids)
    fused = [chunk_map[cid] for cid in rrf_scores]
    for item in fused:
        item.rrf_score = rrf_scores[item.chunk_id]
    fused.sort(key=lambda x: x.rrf_score, reverse=True)
    shortlist = fused[:candidate_pool]

    if use_reranker and shortlist:
        scores = rerank_texts(query, [c.extracted_text for c in shortlist])
        for item, score in zip(shortlist, scores):
            item.rerank_score = score
        if any(s != 0.0 for s in scores):
            shortlist.sort(key=lambda x: (x.rerank_score, x.rrf_score), reverse=True)

    return shortlist[:top_k]
