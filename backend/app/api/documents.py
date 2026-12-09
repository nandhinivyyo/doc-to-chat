import hashlib
import logging
import re
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse

from app.chunking.pipeline import chunk_document
from app.classification.classifier import classify_document
from app.classification.storage import load_classified_document
from app.core.config import Settings, get_settings
from app.db.database import (
    find_document_by_sha256,
    list_documents_from_db,
    sync_existing_data_to_db,
    upsert_document,
)
from app.extraction.pdf_extractor import PDFExtractionError, extract_pdf_document
from app.extraction.storage import (
    get_document_image_dir,
    list_document_summaries,
    load_document_summary,
    load_extraction_result,
)
from app.schemas.classification import ClassifiedDocumentResponse
from app.schemas.document import (
    DocumentExtractionResponse,
    DocumentListResponse,
    DocumentSummary,
)
from app.schemas.outline import DocumentOutline
from app.schemas.rag import ImageSearchResponse
from app.schemas.search import SemanticSearchRequest
from app.services.chunking_selection import auto_select_best_chunking_method
from app.services.document_outline import (
    load_document_outline,
    regenerate_document_metadata_and_outline,
)
from app.services.image_retriever import retrieve_images_for_query
from app.vectorstore.image_index import build_and_save_image_index

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/documents", tags=["documents"])


def _sanitize_filename(filename: str) -> str:
    """Keep only safe filename characters while preserving extension."""
    base = Path(filename).name
    sanitized = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")
    return sanitized or "document.pdf"


@router.get("", response_model=DocumentListResponse)
def get_documents(settings: Settings = Depends(get_settings)) -> DocumentListResponse:
    """List all processed PDF documents backed by SQLite and filesystem metadata."""
    fs_summaries = list_document_summaries(settings.extracted_storage_path)
    try:
        db_summaries = list_documents_from_db(settings.sqlite_db_file)
        if len(db_summaries) < len(fs_summaries):
            sync_existing_data_to_db(
                settings.extracted_storage_path,
                settings.chunk_outputs_path,
                settings.sqlite_db_file,
            )
            db_summaries = list_documents_from_db(settings.sqlite_db_file)
        if db_summaries:
            return DocumentListResponse(documents=db_summaries)
    except Exception as exc:
        logger.warning("SQLite read fallback to filesystem metadata: %s", exc)
    return DocumentListResponse(documents=fs_summaries)


def _find_duplicate_document(file_sha256: str, settings: Settings):
    """Return an already-processed DocumentSummary if the exact PDF bytes were uploaded before."""
    try:
        existing_in_db = find_document_by_sha256(settings.sqlite_db_file, file_sha256)
        if existing_in_db is not None and (settings.extracted_storage_path / "metadata" / f"{existing_in_db.document_id}.json").is_file():
            return existing_in_db
    except Exception:
        pass
    for summary in list_document_summaries(settings.extracted_storage_path):
        if summary.file_sha256 == file_sha256:
            return summary
        pdf_candidate = settings.pdf_storage_path / f"{summary.document_id}.pdf"
        if pdf_candidate.is_file():
            existing_sha = hashlib.sha256(pdf_candidate.read_bytes()).hexdigest()
            if existing_sha == file_sha256:
                return summary
    return None


@router.post("/upload", response_model=DocumentSummary, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    settings: Settings = Depends(get_settings),
) -> DocumentSummary:
    """Upload a single PDF file and run multimodal content extraction."""
    if not file.filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No file name provided.",
        )

    safe_name = _sanitize_filename(file.filename)
    if not safe_name.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type for '{safe_name}'. Only .pdf files are supported.",
        )

    content = await file.read()
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Uploaded file '{safe_name}' is empty.",
        )

    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {settings.max_upload_size_mb} MB.",
        )

    if not content.lstrip().startswith(b"%PDF-"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File '{safe_name}' does not have a valid PDF header (%PDF-).",
        )

    upload_sha256 = hashlib.sha256(content).hexdigest()
    duplicate = _find_duplicate_document(upload_sha256, settings)
    if duplicate is not None:
        logger.info(
            "Duplicate PDF upload detected for '%s' (sha256=%s); reusing existing document '%s'.",
            safe_name,
            upload_sha256[:12],
            duplicate.document_id,
        )
        return duplicate

    stem = Path(safe_name).stem[:40]
    document_id = f"{stem}_{uuid.uuid4().hex[:8]}"

    pdf_dir = settings.pdf_storage_path
    pdf_dir.mkdir(parents=True, exist_ok=True)
    saved_pdf_path = pdf_dir / f"{document_id}.pdf"
    saved_pdf_path.write_bytes(content)

    logger.info("Uploaded PDF saved as '%s' (%d bytes)", saved_pdf_path.name, len(content))

    try:
        result = extract_pdf_document(
            pdf_path=saved_pdf_path,
            document_id=document_id,
            settings=settings,
            original_filename=safe_name,
        )
    except PDFExtractionError as exc:
        logger.error("Extraction failed for '%s': %s", safe_name, exc)
        if saved_pdf_path.exists():
            saved_pdf_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    try:
        upsert_document(settings.sqlite_db_file, result.summary)
    except Exception as exc:
        logger.warning("SQLite upsert skipped after extraction for '%s': %s", document_id, exc)

    try:
        classify_document(
            document_id=document_id,
            settings=settings,
            pdf_path=saved_pdf_path,
        )
    except Exception as exc:
        logger.error("Phase 3 classification failed after upload for '%s': %s", document_id, exc)

    try:
        chunk_document(document_id=document_id, settings=settings)
        auto_sel = auto_select_best_chunking_method(document_id=document_id, settings=settings)
        logger.info(
            "Auto-selected best chunking method for '%s': method='%s', score=%s, vectors=%d",
            document_id,
            auto_sel.selected_method,
            auto_sel.quality_score,
            auto_sel.active_index_vector_count,
        )
    except Exception as exc:
        logger.error("Automatic chunking/selection failed after upload for '%s': %s", document_id, exc)

    try:
        build_and_save_image_index(document_id=document_id, settings=settings)
    except Exception as exc:
        logger.warning("Image FAISS indexing skipped/failed after upload for '%s': %s", document_id, exc)

    return result.summary


@router.get("/{document_id}", response_model=DocumentSummary)
def get_document(
    document_id: str,
    settings: Settings = Depends(get_settings),
) -> DocumentSummary:
    """Retrieve document-level metadata and extraction counts."""
    try:
        return load_document_summary(settings.extracted_storage_path, document_id)
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{document_id}' not found.",
        ) from exc


@router.get("/{document_id}/extraction", response_model=DocumentExtractionResponse)
def get_document_extraction(
    document_id: str,
    settings: Settings = Depends(get_settings),
) -> DocumentExtractionResponse:
    """Retrieve full extracted text, tables, images, and page metadata."""
    try:
        return load_extraction_result(settings.extracted_storage_path, document_id)
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Extraction data for document '{document_id}' not found.",
        ) from exc


@router.post("/{document_id}/classify", response_model=ClassifiedDocumentResponse)
def run_document_classification(
    document_id: str,
    settings: Settings = Depends(get_settings),
) -> ClassifiedDocumentResponse:
    """Run or re-run Phase 3 content classification and cleanup for a document."""
    try:
        return classify_document(document_id=document_id, settings=settings)
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Extraction data for document '{document_id}' not found.",
        ) from exc


@router.get("/{document_id}/classification", response_model=ClassifiedDocumentResponse)
def get_document_classification(
    document_id: str,
    settings: Settings = Depends(get_settings),
) -> ClassifiedDocumentResponse:
    """Retrieve Phase 3 classified content, generating it on demand if not yet cached."""
    try:
        return load_classified_document(settings.extracted_storage_path, document_id)
    except FileNotFoundError:
        try:
            return classify_document(document_id=document_id, settings=settings)
        except FileNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Document '{document_id}' not found.",
            ) from exc


@router.get("/{document_id}/images/{file_name}")
def get_extracted_image(
    document_id: str,
    file_name: str,
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    """Serve an extracted image file safely."""
    safe_file = Path(file_name).name
    if safe_file != file_name or ".." in document_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid image path.")

    image_dir = get_document_image_dir(settings.extracted_storage_path, document_id).resolve()
    target = (image_dir / safe_file).resolve()
    if not str(target).startswith(str(image_dir)) or not target.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Image '{safe_file}' not found for document '{document_id}'.",
        )

    media_type = "image/jpeg" if target.suffix.lower() in (".jpg", ".jpeg") else "image/png"
    return FileResponse(target, media_type=media_type)


@router.get("/{document_id}/pdf")
def get_document_pdf(
    document_id: str,
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    """Serve the original uploaded PDF file safely for inline viewing."""
    safe_doc = Path(document_id).name
    if safe_doc != document_id or ".." in document_id or not safe_doc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid document ID.")

    pdf_dir = settings.pdf_storage_path.resolve()
    target = (pdf_dir / f"{safe_doc}.pdf").resolve()
    if not str(target).startswith(str(pdf_dir)) or not target.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Original PDF file for document '{document_id}' not found.",
        )

    return FileResponse(
        target,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{safe_doc}.pdf"'},
    )


@router.get("/{document_id}/outline", response_model=DocumentOutline)
def get_document_outline(
    document_id: str,
    settings: Settings = Depends(get_settings),
) -> DocumentOutline:
    """Retrieve the structured document outline, generating it safely on demand if missing."""
    try:
        return load_document_outline(settings.extracted_storage_path, document_id)
    except FileNotFoundError:
        try:
            return regenerate_document_metadata_and_outline(document_id=document_id, settings=settings)
        except FileNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Document '{document_id}' not found.",
            ) from exc


@router.post("/{document_id}/outline/regenerate", response_model=DocumentOutline)
def regenerate_outline_and_metadata(
    document_id: str,
    settings: Settings = Depends(get_settings),
) -> DocumentOutline:
    """Safely re-run spatial metadata enrichment and regenerate outline.json without altering FAISS."""
    try:
        return regenerate_document_metadata_and_outline(document_id=document_id, settings=settings)
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{document_id}' not found.",
        ) from exc


@router.post("/{document_id}/images/search", response_model=ImageSearchResponse)
def search_document_images(
    document_id: str,
    payload: SemanticSearchRequest,
    settings: Settings = Depends(get_settings),
) -> ImageSearchResponse:
    """Retrieve matching non-decorative document images via metadata + image FAISS index."""
    try:
        res = retrieve_images_for_query(
            document_id=document_id,
            query=payload.query,
            settings=settings,
            top_k=payload.top_k,
            force_search=True,
        )
        return ImageSearchResponse(
            query=payload.query,
            top_k=payload.top_k,
            document_id=document_id,
            model=settings.embedding_model_name,
            total_found=len(res.images),
            results=res.images,
        )
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{document_id}' not found.",
        ) from exc


@router.post("/{document_id}/images/index")
def rebuild_document_image_index(
    document_id: str,
    settings: Settings = Depends(get_settings),
) -> dict:
    """Build or rebuild the image metadata FAISS index without modifying text or table indexes."""
    try:
        count, metadata_path = build_and_save_image_index(document_id=document_id, settings=settings)
        return {
            "document_id": document_id,
            "image_vectors": count,
            "model": settings.embedding_model_name,
            "metadata_file": metadata_path.name,
            "status": "completed",
        }
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{document_id}' not found.",
        ) from exc

