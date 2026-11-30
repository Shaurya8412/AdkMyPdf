import logging
import time
import uuid
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.rate_limit import limit_by_user
from app.db.database import get_db
from app.db.models import Chunk, Document, User
from app.schemas.documents import ChunkRead, DocumentRead
from app.security.auth import get_current_user
from app.services import embeddings, summarizer, vector_store
from app.services.chunker import chunk_pages
from app.services.pdf_processor import PDFProcessingError, extract_pages

router = APIRouter(prefix="/documents", tags=["documents"])
logger = logging.getLogger("uvicorn.error")  # temporary until Phase 6 logging

READ_BLOCK = 1024 * 1024  # 1 MB


def _save_upload(file: UploadFile, path: Path, max_bytes: int) -> int:
    """Stream the upload to disk, enforcing the size cap and the PDF signature."""
    size = 0
    with open(path, "wb") as out:
        while block := file.file.read(READ_BLOCK):
            if size == 0 and not block.startswith(b"%PDF-"):
                raise HTTPException(
                    status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Only PDF files are accepted"
                )
            size += len(block)
            if size > max_bytes:
                raise HTTPException(
                    413,
                    f"File too large (limit {settings.max_upload_mb} MB)",
                )
            out.write(block)
    if size == 0:
        raise HTTPException(422, "Uploaded file is empty")
    return size


def _get_owned_document(db: Session, document_id: int, user: User) -> Document:
    """Ownership is part of the query itself, so other users' IDs simply don't exist."""
    document = db.scalar(
        select(Document).where(Document.id == document_id, Document.owner_id == user.id)
    )
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    return document


# Plain `def` routes: PDF parsing and embedding are blocking, so FastAPI runs them
# in a threadpool.
@router.post(
    "",
    response_model=DocumentRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(limit_by_user("upload", 10))],
)
def upload_document(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    user_dir = settings.upload_dir / str(user.id)
    user_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}.pdf"  # the client's filename is never used here
    path = user_dir / stored_name
    index_document_id: int | None = None

    try:
        size = _save_upload(file, path, settings.max_upload_mb * 1024 * 1024)
        try:
            result = extract_pages(path, settings.max_pdf_pages)
        except PDFProcessingError as exc:
            raise HTTPException(422, str(exc))

        pieces = chunk_pages(result.pages, settings.chunk_size, settings.chunk_overlap)
        if not pieces:
            raise HTTPException(
                422,
                "No extractable text found. Scanned or image-only PDFs are not "
                "supported (OCR is not implemented).",
            )

        document = Document(
            owner_id=user.id,
            original_filename=(file.filename or "document.pdf")[:255],
            stored_filename=stored_name,
            size_bytes=size,
            page_count=result.page_count,
            chunk_count=len(pieces),
            embedding_model=settings.embedding_model,
        )
        document.chunks = [
            Chunk(chunk_index=i, page_number=page, text=text)
            for i, (page, text) in enumerate(pieces)
        ]
        db.add(document)
        db.flush()  # assigns document.id, which names the index file
        index_document_id = document.id

        started = time.perf_counter()
        try:
            # Row i of `vectors` is the embedding of chunk_index i.
            vectors = embeddings.embed_texts([text for _, text in pieces])
        except Exception:
            logger.exception("Embedding failed during upload")
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "Embedding failed; nothing was saved",
            )
        vector_store.build_index(document.id, vectors)
        document.embedding_dim = int(vectors.shape[1])
        document.summary = summarizer.make_summary(pieces)
        db.commit()
        logger.info(
            "Embedded and indexed %d chunks in %.2fs", len(pieces), time.perf_counter() - started
        )
    except Exception:
        # Any failure: leave no database rows, PDF file or index file behind.
        db.rollback()
        path.unlink(missing_ok=True)
        if index_document_id is not None:
            vector_store.delete_index(index_document_id)
        raise

    db.refresh(document)
    return document


@router.get("", response_model=list[DocumentRead])
def list_documents(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    return db.scalars(
        select(Document).where(Document.owner_id == user.id).order_by(Document.id.desc())
    ).all()


@router.get("/{document_id}", response_model=DocumentRead)
def get_document(
    document_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return _get_owned_document(db, document_id, user)


@router.get("/{document_id}/chunks", response_model=list[ChunkRead])
def list_chunks(
    document_id: int,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    document = _get_owned_document(db, document_id, user)
    return db.scalars(
        select(Chunk)
        .where(Chunk.document_id == document.id)
        .order_by(Chunk.chunk_index)
        .offset(offset)
        .limit(limit)
    ).all()


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    document = _get_owned_document(db, document_id, user)
    doc_id = document.id
    path = settings.upload_dir / str(document.owner_id) / document.stored_filename
    db.delete(document)  # cascades to chunks
    db.commit()
    # Files last: a leftover file is harmless, a row pointing at a missing file is not.
    path.unlink(missing_ok=True)
    vector_store.delete_index(doc_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)