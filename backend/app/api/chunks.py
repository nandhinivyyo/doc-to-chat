from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, status

from app.chunking.pipeline import chunk_document
from app.chunking.storage import (
    load_chunk_summary,
    load_document_chunks,
    load_image_chunks,
    load_method_chunks,
    load_table_chunks,
)
from app.core.config import Settings, get_settings
from app.schemas.chunking import (
    ALL_CHUNKING_METHODS,
    ChunkSummaryResponse,
    ChunkingParameters,
    DocumentChunkingResponse,
    ImageChunksResponse,
    MethodChunksResponse,
    TableChunksResponse,
)
from app.schemas.evaluation import (
    DocumentChunkingEvaluationResponse,
    DocumentRelevanceEvaluationResponse,
    RelevanceEvaluationRequest,
)
from app.schemas.selection import (
    ChunkingSelectionRequest,
    ChunkingSelectionResponse,
    ChunkingSelectionStatusResponse,
)
from app.services.chunking_evaluator import evaluate_document_chunking
from app.services.relevance_evaluator import (
    evaluate_chunking_relevance,
    get_relevance_evaluation_status,
)
from app.services.chunking_selection import (
    InsufficientEvaluationEvidenceError,
    auto_select_best_chunking_method,
    get_chunking_selection_status,
    select_chunking_method,
)

router = APIRouter(prefix="/api/documents", tags=["chunks"])


@router.post("/{document_id}/chunk", response_model=DocumentChunkingResponse)
def run_document_chunking(
    document_id: str,
    params: Optional[ChunkingParameters] = Body(default=None),
    settings: Settings = Depends(get_settings),
) -> DocumentChunkingResponse:
    """Run Phase 4 chunking across all 8 text methods plus table and image chunks."""
    try:
        result = chunk_document(document_id=document_id, settings=settings, params=params)
        auto_select_best_chunking_method(document_id=document_id, settings=settings)
        return result
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{document_id}' not found.",
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get("/{document_id}/chunks", response_model=DocumentChunkingResponse)
def get_document_chunks(
    document_id: str,
    settings: Settings = Depends(get_settings),
) -> DocumentChunkingResponse:
    """Retrieve Phase 4 chunking output, generating it on demand if not yet cached."""
    try:
        return load_document_chunks(settings.chunk_outputs_path, document_id)
    except FileNotFoundError:
        try:
            return chunk_document(document_id=document_id, settings=settings)
        except FileNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Document '{document_id}' not found.",
            ) from exc


@router.get("/{document_id}/chunks/summary", response_model=ChunkSummaryResponse)
def get_chunks_summary(
    document_id: str,
    settings: Settings = Depends(get_settings),
) -> ChunkSummaryResponse:
    """Read-only summary and statistics across all 8 chunking methods, tables, and images."""
    try:
        return load_chunk_summary(settings.chunk_outputs_path, document_id)
    except FileNotFoundError:
        try:
            chunk_document(document_id=document_id, settings=settings)
            return load_chunk_summary(settings.chunk_outputs_path, document_id)
        except FileNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Document '{document_id}' not found.",
            ) from exc


@router.get("/{document_id}/chunks/tables", response_model=TableChunksResponse)
def get_table_chunks(
    document_id: str,
    settings: Settings = Depends(get_settings),
) -> TableChunksResponse:
    """Read-only endpoint returning structured table chunks."""
    try:
        return load_table_chunks(settings.chunk_outputs_path, document_id)
    except FileNotFoundError:
        try:
            chunk_document(document_id=document_id, settings=settings)
            return load_table_chunks(settings.chunk_outputs_path, document_id)
        except FileNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Document '{document_id}' not found.",
            ) from exc


@router.get("/{document_id}/chunks/images", response_model=ImageChunksResponse)
def get_image_chunks(
    document_id: str,
    settings: Settings = Depends(get_settings),
) -> ImageChunksResponse:
    """Read-only endpoint returning non-decorative content image chunks."""
    try:
        return load_image_chunks(settings.chunk_outputs_path, document_id)
    except FileNotFoundError:
        try:
            chunk_document(document_id=document_id, settings=settings)
            return load_image_chunks(settings.chunk_outputs_path, document_id)
        except FileNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Document '{document_id}' not found.",
            ) from exc


@router.get("/{document_id}/chunks/{method}", response_model=MethodChunksResponse)
def get_method_chunks(
    document_id: str,
    method: str,
    settings: Settings = Depends(get_settings),
) -> MethodChunksResponse:
    """Retrieve text chunks and statistics for one specific chunking method."""
    if method not in ALL_CHUNKING_METHODS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported chunking method '{method}'. Expected one of: {', '.join(ALL_CHUNKING_METHODS)}.",
        )

    try:
        return load_method_chunks(settings.chunk_outputs_path, document_id, method)
    except FileNotFoundError:
        try:
            chunk_document(document_id=document_id, settings=settings)
            return load_method_chunks(settings.chunk_outputs_path, document_id, method)
        except FileNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Document '{document_id}' not found.",
            ) from exc


@router.get(
    "/{document_id}/chunking/evaluation",
    response_model=DocumentChunkingEvaluationResponse,
)
def get_chunking_evaluation(
    document_id: str,
    refresh: bool = False,
    settings: Settings = Depends(get_settings),
) -> DocumentChunkingEvaluationResponse:
    """Evaluate all 8 chunking methods, cache results per document, and return best-method recommendation."""
    try:
        eval_result = evaluate_document_chunking(
            document_id=document_id,
            settings=settings,
            force_recompute=refresh,
        )
        sel_status = get_chunking_selection_status(document_id=document_id, settings=settings)
        if not sel_status.has_selection or sel_status.is_stale or refresh:
            auto_select_best_chunking_method(document_id=document_id, settings=settings)
        return eval_result
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{document_id}' not found.",
        ) from exc


@router.get(
    "/{document_id}/chunking/selection",
    response_model=ChunkingSelectionStatusResponse,
)
def get_active_chunking_selection(
    document_id: str,
    settings: Settings = Depends(get_settings),
) -> ChunkingSelectionStatusResponse:
    """Return the persisted active chunking method and index status for a document."""
    try:
        return get_chunking_selection_status(document_id=document_id, settings=settings)
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{document_id}' not found.",
        ) from exc


@router.post(
    "/{document_id}/chunking/select",
    response_model=ChunkingSelectionResponse,
)
def select_active_chunking_method(
    document_id: str,
    payload: ChunkingSelectionRequest,
    settings: Settings = Depends(get_settings),
) -> ChunkingSelectionResponse:
    """Select recommended or manual chunking method and build/reuse its active FAISS text index."""
    try:
        return select_chunking_method(
            document_id=document_id,
            request=payload,
            settings=settings,
        )
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{document_id}' not found.",
        ) from exc
    except (InsufficientEvaluationEvidenceError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get(
    "/{document_id}/chunking/relevance",
    response_model=DocumentRelevanceEvaluationResponse,
)
def get_document_chunking_relevance(
    document_id: str,
    settings: Settings = Depends(get_settings),
) -> DocumentRelevanceEvaluationResponse:
    """Return cached Context Relevance Score (%) evaluation or default question preview."""
    try:
        return get_relevance_evaluation_status(document_id=document_id, settings=settings)
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{document_id}' not found.",
        ) from exc


@router.post(
    "/{document_id}/chunking/relevance",
    response_model=DocumentRelevanceEvaluationResponse,
)
def run_document_chunking_relevance(
    document_id: str,
    request: Optional[RelevanceEvaluationRequest] = Body(default=None),
    settings: Settings = Depends(get_settings),
) -> DocumentRelevanceEvaluationResponse:
    """Evaluate Context Relevance + weighted selection across all 8 methods and sync active RAG index."""
    try:
        eval_res = evaluate_chunking_relevance(
            document_id=document_id,
            settings=settings,
            request=request,
        )
        if (
            eval_res.status == "completed"
            and eval_res.evaluation_mode == "fast_local"
            and eval_res.best_method_by_selection
        ):
            winner_row = next(
                (m for m in eval_res.methods if m.method_name == eval_res.best_method_by_selection),
                None,
            )
            rel_pct = round(eval_res.relevance_weight * 100)
            str_pct = round(eval_res.structural_weight * 100)
            select_chunking_method(
                document_id=document_id,
                request=ChunkingSelectionRequest(
                    selection_type="recommended",
                    method=eval_res.best_method_by_selection,
                    allow_fallback=True,
                ),
                settings=settings,
                weighted_selection_score=winner_row.weighted_selection_score if winner_row else None,
                relevance_score=winner_row.context_relevance_score_pct if winner_row else None,
                structural_score=winner_row.overall_quality_score if winner_row else None,
                relevance_weight=eval_res.relevance_weight,
                structural_weight=eval_res.structural_weight,
                selection_basis=f"PDF Chunking Selection Score ({rel_pct}% Context Relevance + {str_pct}% Structural Quality)",
            )
        return eval_res
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{document_id}' not found.",
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
