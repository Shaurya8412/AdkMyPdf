import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.rate_limit import limit_by_user
from app.db.database import get_db
from app.db.models import Document, User
from app.schemas.search import SearchRequest, SearchResponse
from app.security.auth import get_current_user
from app.services import embeddings, retrieval

router = APIRouter(tags=["search"])
logger = logging.getLogger("uvicorn.error")  # temporary until Phase 6 logging


@router.post("/search", response_model=SearchResponse)
def search(
    payload: SearchRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    # Ownership is part of the query: only this user's documents can ever be searched.
    query = select(Document).where(Document.owner_id == user.id)
    if payload.document_id is not None:
        query = query.where(Document.id == payload.document_id)
    documents = list(db.scalars(query))

    if payload.document_id is not None and not documents:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    if not documents:
        return SearchResponse(query=payload.query, results=[], skipped_document_ids=[])

    try:
        query_vector = embeddings.embed_texts([payload.query])[0]
    except Exception:
        logger.exception("Query embedding failed")
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Embedding model unavailable"
        )

    results, skipped = retrieval.retrieve(
        db, documents, query_vector, payload.top_k, settings.min_score
    )
    return SearchResponse(
        query=payload.query, results=results, skipped_document_ids=skipped
    )