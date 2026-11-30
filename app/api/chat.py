import logging
import time

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.rate_limit import limit_by_user
from app.db.database import get_db
from app.db.models import Document, User
from app.schemas.chat import ChatRequest, ChatResponse, ChatSource
from app.security.auth import get_current_user
from app.services import embeddings, llm_client, rag_service, retrieval

router = APIRouter(tags=["chat"])
logger = logging.getLogger("uvicorn.error")  # temporary until Phase 6 logging


def _no_answer(payload: ChatRequest, answer: str, skipped: list[int]) -> ChatResponse:
    return ChatResponse(
        question=payload.question,
        answer=answer,
        grounded=False,
        sources=[],
        skipped_document_ids=skipped,
    )


# Plain `def`: embedding and the LLM call block, so FastAPI runs this in a threadpool.
@router.post("/chat", response_model=ChatResponse)
def chat(
    payload: ChatRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    # Ownership is part of the query: only this user's documents can ever be used.
    query = select(Document).where(Document.owner_id == user.id)
    if payload.document_id is not None:
        query = query.where(Document.id == payload.document_id)
    documents = list(db.scalars(query))

    if payload.document_id is not None and not documents:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    if not documents:
        return _no_answer(
            payload, "You have no documents to search yet. Upload a PDF first.", []
        )

    try:
        query_vector = embeddings.embed_texts([payload.question])[0]
    except Exception:
        logger.exception("Question embedding failed")
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Embedding model unavailable"
        )

    results, skipped = retrieval.retrieve(
        db, documents, query_vector, payload.top_k, settings.min_score
    )

    overviews = []
    overview_chars = 0
    for doc in documents:
        if doc.summary:
            if overview_chars + len(doc.summary) > 3000:
                break
            overviews.append((doc.original_filename, doc.summary))
            overview_chars += len(doc.summary)

    if not results:
        logger.info("chat: documents=%d retrieved=0 llm_called=no", len(documents))
        return _no_answer(payload, rag_service.NO_EVIDENCE_ANSWER, skipped)

    expanded = retrieval.with_neighbors(db, results, settings.chat_expand_top)
    context = rag_service.select_context(expanded, settings.chat_max_context_chars)

    started = time.perf_counter()
    try:
        raw = llm_client.complete(
            rag_service.build_messages(payload.question, context, overviews)
        )
    except llm_client.LLMError as exc:
        raise HTTPException(exc.http_status, exc.public_message)
    # Only counts and timing are logged, never the question, excerpts or answer.
    logger.info(
        "chat: documents=%d retrieved=%d context_chunks=%d llm_seconds=%.2f",
        len(documents),
        len(results),
        len(context),
        time.perf_counter() - started,
    )

    answer, grounded, cited, note = rag_service.interpret(raw, len(context))
    if not grounded and not context and overviews and note == rag_service.UNVERIFIED_NOTE:
        note = "Answered from the document summary, so there is no single page to cite."
    sources = [
        ChatSource(
            document_id=context[n - 1]["document_id"],
            filename=context[n - 1]["filename"],
            page_number=context[n - 1]["page_number"],
            chunk_index=context[n - 1]["chunk_index"],
            score=context[n - 1]["score"],
            is_neighbor=context[n - 1].get("is_neighbor", False),
            text=context[n - 1]["text"],
        )
        for n in cited
    ]
    return ChatResponse(
        question=payload.question,
        answer=answer,
        grounded=grounded,
        sources=sources,
        note=note,
        skipped_document_ids=skipped,
    )