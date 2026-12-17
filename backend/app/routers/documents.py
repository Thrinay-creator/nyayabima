import uuid
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import AnonymousSession, Document, DocumentChunk
from app.routers.cases import get_owned_case
from app.schemas import DocumentChunkOut, DocumentConfirmTypeRequest, DocumentOut
from app.security import get_current_session
from app.services.chunker import chunk_pages
from app.services.embeddings import LocalModelUnavailableError, embed_texts
from app.services.pdf_processor import PDFProcessingError, process_pdf
from app.services.storage import (
    delete_private_pdf,
    enforce_global_storage_quota,
    load_private_pdf_bytes,
    save_private_pdf,
    validate_pdf_upload,
)

router = APIRouter(prefix="/api/documents", tags=["documents"])


def _get_owned_document(db: Session, document_id: UUID, user_id: UUID) -> Document:
    doc = db.query(Document).filter(Document.document_id == document_id, Document.user_id == user_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    return doc


@router.post("/upload", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
async def upload_document(
    case_id: UUID = Form(...),
    document_type: str | None = Form(default=None),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    session: AnonymousSession = Depends(get_current_session),
):
    case = get_owned_case(db, case_id, session.owner_id)
    existing_docs = db.query(Document).filter(Document.case_id == case.case_id, Document.user_id == session.owner_id).count()
    if existing_docs >= settings.MAX_DOCS_PER_CASE:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Maximum {settings.MAX_DOCS_PER_CASE} documents allowed per case.",
        )

    raw_bytes = await file.read()
    filename = file.filename or "document.pdf"
    validate_pdf_upload(raw_bytes, filename)
    if settings.STORAGE_BACKEND.lower() == "postgres_bytea":
        enforce_global_storage_quota(db, len(raw_bytes))

    doc_id = uuid.uuid4()
    storage_backend, file_path, file_bytes = save_private_pdf(session.owner_id, case.case_id, doc_id, raw_bytes)

    doc = Document(
        document_id=doc_id,
        case_id=case.case_id,
        user_id=session.owner_id,
        document_type=document_type if document_type in ("policy", "rejection_letter", "supporting_doc") else "unknown",
        storage_backend=storage_backend,
        file_path=file_path,
        file_bytes=file_bytes,
        file_size_bytes=len(raw_bytes),
        original_filename=filename[:255],
        processing_status="processing",
    )
    db.add(doc)
    db.commit()

    try:
        extraction = process_pdf(raw_bytes, filename, requested_type=document_type)
        chunk_drafts = chunk_pages(extraction.pages)
        embeddings = embed_texts([c.extracted_text for c in chunk_drafts])

        chunk_objects = [
            DocumentChunk(
                document_id=doc.document_id,
                case_id=case.case_id,
                user_id=session.owner_id,
                page_number=draft.page_number,
                section_heading=draft.section_heading,
                clause_number=draft.clause_number,
                chunk_index=draft.chunk_index,
                extracted_text=draft.extracted_text,
                embedding=emb,
            )
            for draft, emb in zip(chunk_drafts, embeddings)
        ]
        db.add_all(chunk_objects)

        doc.document_type = extraction.document_type
        doc.classification_confidence = extraction.classification_confidence
        doc.needs_type_confirmation = extraction.needs_type_confirmation
        doc.ocr_used = extraction.ocr_used
        doc.page_count = extraction.page_count
        doc.extracted_metadata = extraction.extracted_metadata
        doc.processing_status = "completed"

        if not case.policy_number and extraction.extracted_metadata.get("policy_number"):
            case.policy_number = extraction.extracted_metadata["policy_number"]
        if not case.claim_number and extraction.extracted_metadata.get("claim_number"):
            case.claim_number = extraction.extracted_metadata["claim_number"]
        case.claim_status = "documents_uploaded"

        db.commit()
        db.refresh(doc)
        return DocumentOut.model_validate(doc)
    except (PDFProcessingError, LocalModelUnavailableError) as exc:
        delete_private_pdf(doc.storage_backend, doc.file_path)
        doc.file_bytes = None
        doc.processing_status = "failed"
        doc.processing_error = str(exc)
        db.commit()
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    except Exception as exc:
        delete_private_pdf(doc.storage_backend, doc.file_path)
        doc.file_bytes = None
        doc.processing_status = "failed"
        doc.processing_error = f"Unexpected processing error: {exc}"
        db.commit()
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=doc.processing_error)


@router.get("/{document_id}/status", response_model=DocumentOut)
def get_document_status(
    document_id: UUID,
    db: Session = Depends(get_db),
    session: AnonymousSession = Depends(get_current_session),
):
    doc = _get_owned_document(db, document_id, session.owner_id)
    return DocumentOut.model_validate(doc)


@router.post("/{document_id}/confirm-type", response_model=DocumentOut)
def confirm_document_type(
    document_id: UUID,
    payload: DocumentConfirmTypeRequest,
    db: Session = Depends(get_db),
    session: AnonymousSession = Depends(get_current_session),
):
    doc = _get_owned_document(db, document_id, session.owner_id)
    doc.document_type = payload.document_type
    doc.needs_type_confirmation = False
    db.commit()
    db.refresh(doc)
    return DocumentOut.model_validate(doc)


@router.get("/{document_id}/chunks", response_model=list[DocumentChunkOut])
def get_document_chunks(
    document_id: UUID,
    page: int | None = None,
    db: Session = Depends(get_db),
    session: AnonymousSession = Depends(get_current_session),
):
    doc = _get_owned_document(db, document_id, session.owner_id)
    q = db.query(DocumentChunk).filter(
        DocumentChunk.document_id == doc.document_id,
        DocumentChunk.user_id == session.owner_id,
    )
    if page is not None:
        q = q.filter(DocumentChunk.page_number == page)
    chunks = q.order_by(DocumentChunk.chunk_index.asc()).all()
    return [DocumentChunkOut.model_validate(c) for c in chunks]


@router.get("/{document_id}/view")
def view_private_document(
    document_id: UUID,
    db: Session = Depends(get_db),
    session: AnonymousSession = Depends(get_current_session),
):
    """Session-authenticated private PDF stream for clickable citation inspection."""
    doc = _get_owned_document(db, document_id, session.owner_id)
    raw_bytes = load_private_pdf_bytes(doc.storage_backend, doc.file_path, doc.file_bytes)
    return Response(
        content=raw_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{doc.original_filename}"'},
    )
