from collections import defaultdict

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import Chunk, Document
from app.services import vector_store


def retrieve(
    db: Session,
    documents: list[Document],
    query_vector: np.ndarray,
    top_k: int,
    min_score: float,
) -> tuple[list[dict], list[int]]:
    """Search each given document, merge by score, return (results, skipped_ids).

    The caller must pass only documents the user owns; this function does not check.
    """
    candidates: list[tuple[float, Document, int]] = []
    skipped: list[int] = []

    for doc in documents:
        compatible = (
            doc.embedding_model == settings.embedding_model
            and doc.embedding_dim == query_vector.shape[0]
        )
        hits = vector_store.search(doc.id, query_vector, top_k) if compatible else None
        if hits is None:  # different model, or the index file is missing
            skipped.append(doc.id)
            continue
        candidates.extend((score, doc, position) for position, score in hits)

    candidates.sort(key=lambda c: c[0], reverse=True)
    best = [c for c in candidates[:top_k] if c[0] >= min_score]

    # Vector position == chunk_index, so one query per document fetches the text/pages.
    wanted: dict[int, list[int]] = defaultdict(list)
    for _, doc, position in best:
        wanted[doc.id].append(position)
    chunks: dict[tuple[int, int], Chunk] = {}
    for doc_id, positions in wanted.items():
        rows = db.scalars(
            select(Chunk).where(
                Chunk.document_id == doc_id, Chunk.chunk_index.in_(positions)
            )
        )
        chunks.update({(doc_id, c.chunk_index): c for c in rows})

    results = []
    for score, doc, position in best:
        chunk = chunks.get((doc.id, position))
        if chunk is None:  # index and database out of sync; skip rather than guess
            continue
        results.append(
            {
                "document_id": doc.id,
                "filename": doc.original_filename,
                "chunk_index": chunk.chunk_index,
                "page_number": chunk.page_number,
                "score": score,
                "text": chunk.text,
            }
        )
    return results, skipped


def with_neighbors(db: Session, results: list[dict], expand_top: int) -> list[dict]:
    """Return results in priority order, adding the chunk right after each of the best
    `expand_top` matches (answers often continue into the next chunk).

    Added chunks have score None and is_neighbor True. A neighbor that was also
    retrieved keeps its own score. Nothing appears twice. Ownership is unchanged:
    neighbors come from the same document as the chunk they follow.
    """
    if expand_top <= 0 or not results:
        return list(results)

    wanted: dict[int, set[int]] = defaultdict(set)
    for result in results[:expand_top]:
        wanted[result["document_id"]].add(result["chunk_index"] + 1)

    following: dict[tuple[int, int], Chunk] = {}
    for doc_id, indexes in wanted.items():
        rows = db.scalars(
            select(Chunk).where(
                Chunk.document_id == doc_id, Chunk.chunk_index.in_(indexes)
            )
        )
        following.update({(doc_id, c.chunk_index): c for c in rows})

    retrieved = {(r["document_id"], r["chunk_index"]): r for r in results}
    ordered: list[dict] = []
    seen: set[tuple[int, int]] = set()

    def add(item: dict) -> None:
        key = (item["document_id"], item["chunk_index"])
        if key not in seen:
            seen.add(key)
            ordered.append(item)

    for rank, result in enumerate(results):
        add(result)
        if rank >= expand_top:
            continue
        key = (result["document_id"], result["chunk_index"] + 1)
        if key in retrieved:
            add(retrieved[key])  # already a match: keep its score, place it next
        elif key in following:
            chunk = following[key]
            add(
                {
                    "document_id": result["document_id"],
                    "filename": result["filename"],
                    "chunk_index": chunk.chunk_index,
                    "page_number": chunk.page_number,
                    "score": None,
                    "text": chunk.text,
                    "is_neighbor": True,
                }
            )
    return ordered