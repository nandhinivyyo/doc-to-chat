import hashlib
import json
import logging
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional, Tuple

from app.chunking.stats import METHOD_LABELS
from app.chunking.storage import get_document_chunk_dir, load_document_chunks
from app.core.config import Settings
from app.embeddings.embedder import embed_texts, format_table_for_embedding
from app.embeddings.pipeline import _build_metadata_items, get_document_vector_dir
from app.schemas.chunking import ALL_CHUNKING_METHODS, DocumentChunkingResponse
from app.schemas.embeddings import VectorMetadataItem
from app.schemas.evaluation import EvaluationWeights
from app.schemas.selection import (
    ActiveIndexManifest,
    ChunkingSelectionRecord,
    ChunkingSelectionRequest,
    ChunkingSelectionResponse,
    ChunkingSelectionStatusResponse,
)
from app.services.chunking_evaluator import (
    compute_chunks_fingerprint,
    evaluate_document_chunking,
)
from app.vectorstore.faiss_store import (
    build_and_save_faiss_index,
    load_faiss_index_and_metadata,
)

logger = logging.getLogger(__name__)

SAFE_FALLBACK_METHOD = "sentence_based"


class InsufficientEvaluationEvidenceError(ValueError):
    """Raised when automatic recommended selection is requested despite insufficient evidence."""


def get_selection_file(chunk_outputs_root: Path, document_id: str) -> Path:
    """Return path to persisted chunking selection metadata for a document."""
    return get_document_chunk_dir(chunk_outputs_root, document_id) / "selection.json"


def get_active_text_dir(vector_store_root: Path, document_id: str) -> Path:
    """Return directory holding the single active selected-method FAISS text index."""
    return get_document_vector_dir(vector_store_root, document_id) / "active_text"


def get_active_text_backup_dir(vector_store_root: Path, document_id: str) -> Path:
    """Return backup directory holding the previous active FAISS text index."""
    return get_document_vector_dir(vector_store_root, document_id) / "active_text_backup"


def compute_method_chunks_fingerprint(chunk_dir: Path, method: str) -> str:
    """Compute SHA-256 fingerprint for one chunking method's persisted chunk JSON."""
    method_file = chunk_dir / "methods" / f"{method}.json"
    hasher = hashlib.sha256()
    hasher.update(method.encode("utf-8"))
    if method_file.is_file():
        hasher.update(method_file.read_bytes())
    return hasher.hexdigest()


def load_selection_record(chunk_outputs_root: Path, document_id: str) -> Optional[ChunkingSelectionRecord]:
    """Load persisted ChunkingSelectionRecord if one has been saved for this document."""
    sel_file = get_selection_file(chunk_outputs_root, document_id)
    if not sel_file.is_file():
        return None
    return ChunkingSelectionRecord.model_validate_json(sel_file.read_text(encoding="utf-8"))


def _save_selection_record(chunk_outputs_root: Path, record: ChunkingSelectionRecord) -> Path:
    sel_file = get_selection_file(chunk_outputs_root, document_id=record.document_id)
    sel_file.parent.mkdir(parents=True, exist_ok=True)
    sel_file.write_text(record.model_dump_json(indent=2), encoding="utf-8")
    return sel_file


def _load_manifest(active_dir: Path) -> Optional[ActiveIndexManifest]:
    manifest_file = active_dir / "index_manifest.json"
    if not manifest_file.is_file():
        return None
    try:
        return ActiveIndexManifest.model_validate_json(manifest_file.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Corrupt active index manifest in '%s': %s", active_dir, exc)
        return None


def _backup_existing_active_index(active_dir: Path, backup_dir: Path) -> bool:
    """Preserve existing active FAISS index into active_text_backup/ before switching or rebuilding."""
    idx_file = active_dir / "index.faiss"
    meta_file = active_dir / "metadata.json"
    if not idx_file.is_file() or not meta_file.is_file():
        return (backup_dir / "index.faiss").is_file()

    backup_dir.mkdir(parents=True, exist_ok=True)
    for fname in ("index.faiss", "metadata.json", "index_manifest.json"):
        src = active_dir / fname
        if src.is_file():
            shutil.copy2(src, backup_dir / fname)
    return True


def _ensure_tables_index_present(
    chunk_data: DocumentChunkingResponse,
    settings: Settings,
) -> None:
    """Ensure independent tables/ FAISS index exists without altering text or image indexes."""
    tables_dir = get_document_vector_dir(settings.vector_store_path, chunk_data.document_id) / "tables"
    if (tables_dir / "index.faiss").is_file() and (tables_dir / "metadata.json").is_file():
        return

    table_chunks = chunk_data.table_chunks
    table_texts = [format_table_for_embedding(tc) for tc in table_chunks]
    table_vectors, table_dim = embed_texts(
        texts=table_texts,
        model_name=settings.embedding_model_name,
        batch_size=settings.embedding_batch_size,
        normalize=True,
    )
    table_meta = _build_metadata_items(
        chunks=table_chunks,
        texts=table_texts,
        content_type="table",
        chunking_method="table",
        model_name=settings.embedding_model_name,
        dimension=table_dim,
        seen_ids=set(),
    )
    build_and_save_faiss_index(table_vectors, table_meta, tables_dir)


def _build_or_reuse_active_index(
    chunk_data: DocumentChunkingResponse,
    target_method: str,
    eval_fingerprint: str,
    method_fingerprint: str,
    settings: Settings,
) -> Tuple[int, int, str, bool]:
    """Build or safely reuse vector_store/<doc_id>/active_text/ using ONLY target_method chunks.

    Returns (vector_count, dimension, embedding_action, backup_available).
    """
    doc_id = chunk_data.document_id
    active_dir = get_active_text_dir(settings.vector_store_path, doc_id)
    backup_dir = get_active_text_backup_dir(settings.vector_store_path, doc_id)
    existing_manifest = _load_manifest(active_dir)

    if (
        existing_manifest is not None
        and existing_manifest.chunking_method == target_method
        and existing_manifest.method_chunks_fingerprint == method_fingerprint
        and existing_manifest.embedding_model == settings.embedding_model_name
    ):
        try:
            idx, meta = load_faiss_index_and_metadata(active_dir)
            if int(idx.ntotal) == len(meta) == existing_manifest.vector_count:
                backup_exists = (backup_dir / "index.faiss").is_file()
                return existing_manifest.vector_count, existing_manifest.embedding_dimension, "reused", backup_exists
        except Exception as exc:
            logger.warning("Existing active index invalid for '%s', rebuilding: %s", doc_id, exc)

    backup_created = _backup_existing_active_index(active_dir, backup_dir)
    previous_method = existing_manifest.chunking_method if existing_manifest else None

    raw_chunks = chunk_data.text_chunks.get(target_method, [])
    valid_pairs = [(c, c.content.strip()) for c in raw_chunks if c.content and c.content.strip()]
    valid_chunks = [p[0] for p in valid_pairs]
    texts = [p[1] for p in valid_pairs]

    vectors, dim = embed_texts(
        texts=texts,
        model_name=settings.embedding_model_name,
        batch_size=settings.embedding_batch_size,
        normalize=True,
    )
    meta_items: List[VectorMetadataItem] = _build_metadata_items(
        chunks=valid_chunks,
        texts=texts,
        content_type="text",
        chunking_method=target_method,
        model_name=settings.embedding_model_name,
        dimension=dim,
        seen_ids=set(),
    )
    build_and_save_faiss_index(vectors, meta_items, active_dir)

    manifest = ActiveIndexManifest(
        document_id=doc_id,
        chunking_method=target_method,
        evaluation_fingerprint=eval_fingerprint,
        method_chunks_fingerprint=method_fingerprint,
        vector_count=len(meta_items),
        embedding_model=settings.embedding_model_name,
        embedding_dimension=dim,
        built_at=datetime.now(timezone.utc),
        previous_method=previous_method,
    )
    (active_dir / "index_manifest.json").write_text(
        manifest.model_dump_json(indent=2),
        encoding="utf-8",
    )

    _ensure_tables_index_present(chunk_data=chunk_data, settings=settings)

    return len(meta_items), dim, "rebuilt", backup_created


def ensure_active_text_index_current(
    document_id: str,
    settings: Settings,
) -> Optional[ChunkingSelectionRecord]:
    """If a selection exists, ensure vector_store/<doc_id>/active_text/ matches its method & current chunks."""
    record = load_selection_record(settings.chunk_outputs_path, document_id)
    if record is None:
        return None

    doc_chunk_dir = get_document_chunk_dir(settings.chunk_outputs_path, document_id)
    current_method_fp = compute_method_chunks_fingerprint(doc_chunk_dir, record.selected_method)
    current_eval_fp = compute_chunks_fingerprint(doc_chunk_dir, EvaluationWeights())

    active_dir = get_active_text_dir(settings.vector_store_path, document_id)
    manifest = _load_manifest(active_dir)

    needs_rebuild = (
        manifest is None
        or manifest.chunking_method != record.selected_method
        or manifest.method_chunks_fingerprint != current_method_fp
        or not (active_dir / "index.faiss").is_file()
    )
    if not needs_rebuild:
        return record

    chunk_data = load_document_chunks(settings.chunk_outputs_path, document_id)
    vec_count, dim, action, backup_ok = _build_or_reuse_active_index(
        chunk_data=chunk_data,
        target_method=record.selected_method,
        eval_fingerprint=current_eval_fp,
        method_fingerprint=current_method_fp,
        settings=settings,
    )
    updated = record.model_copy(
        update={
            "evaluation_fingerprint": current_eval_fp,
            "method_chunks_fingerprint": current_method_fp,
            "active_index_method": record.selected_method,
            "active_index_vector_count": vec_count,
            "embedding_model": settings.embedding_model_name,
            "embedding_dimension": dim,
            "backup_available": backup_ok,
            "selection_status": "active",
        }
    )
    _save_selection_record(settings.chunk_outputs_path, updated)
    logger.info(
        "Synchronized stale/missing active text FAISS index for '%s' -> method='%s' (%s, vectors=%d).",
        document_id,
        record.selected_method,
        action,
        vec_count,
    )
    return updated


def select_chunking_method(
    document_id: str,
    request: ChunkingSelectionRequest,
    settings: Settings,
    weighted_selection_score: Optional[float] = None,
    relevance_score: Optional[float] = None,
    structural_score: Optional[float] = None,
    relevance_weight: Optional[float] = None,
    structural_weight: Optional[float] = None,
    selection_basis: Optional[str] = None,
) -> ChunkingSelectionResponse:
    """Select the recommended or manual chunking method and build/reuse the active text FAISS index."""
    evaluation = evaluate_document_chunking(document_id=document_id, settings=settings)
    chunk_data = load_document_chunks(settings.chunk_outputs_path, document_id)
    doc_chunk_dir = get_document_chunk_dir(settings.chunk_outputs_path, document_id)

    sel_status = "active"
    quality_score: Optional[float] = None
    override_method: Optional[str] = None

    if request.selection_type == "recommended":
        rec = evaluation.recommendation
        if rec.status == "insufficient_evidence" or not rec.recommended_method:
            if not request.allow_fallback:
                raise InsufficientEvaluationEvidenceError(
                    "Automatic recommendation cannot proceed because document evaluation reported "
                    "insufficient evidence. Select one of the 8 methods manually (or pass allow_fallback=true "
                    f"to use safe fallback '{SAFE_FALLBACK_METHOD}')."
                )
            chosen_method = SAFE_FALLBACK_METHOD
            sel_status = "insufficient_evidence_fallback"
            quality_score = None
        elif request.method and request.method in ALL_CHUNKING_METHODS:
            # Allow weighted evaluator to supply the PDF-wise weighted winner while recording selection_type='recommended'
            chosen_method = request.method
            matched_eval = next(
                (m for m in evaluation.methods if m.method_name == chosen_method),
                None,
            )
            quality_score = weighted_selection_score or (
                matched_eval.overall_quality_score if matched_eval else rec.recommended_score
            )
            override_method = chosen_method
        else:
            chosen_method = rec.recommended_method
            quality_score = weighted_selection_score or rec.recommended_score
    else:
        if not request.method or request.method not in ALL_CHUNKING_METHODS:
            allowed = ", ".join(ALL_CHUNKING_METHODS)
            raise ValueError(
                f"Manual selection requires a valid 'method' from: {allowed}."
            )
        chosen_method = request.method
        matched_eval = next(
            (m for m in evaluation.methods if m.method_name == chosen_method),
            None,
        )
        quality_score = matched_eval.overall_quality_score if matched_eval else None

    method_label = METHOD_LABELS.get(chosen_method, chosen_method)
    method_fp = compute_method_chunks_fingerprint(doc_chunk_dir, chosen_method)

    vec_count, dim, embedding_action, backup_ok = _build_or_reuse_active_index(
        chunk_data=chunk_data,
        target_method=chosen_method,
        eval_fingerprint=evaluation.chunks_fingerprint,
        method_fingerprint=method_fp,
        settings=settings,
    )

    rel_w = relevance_weight if relevance_weight is not None else settings.selection_relevance_weight
    str_w = structural_weight if structural_weight is not None else settings.selection_structural_weight
    if selection_basis is None:
        selection_basis = (
            f"Weighted Score ({int(round(rel_w * 100))}% Context Relevance + {int(round(str_w * 100))}% Structural Quality)"
            if weighted_selection_score is not None
            else ("Manual selection" if request.selection_type == "manual" else "Structural evaluation recommendation")
        )

    matched_struct = next(
        (m.overall_quality_score for m in evaluation.methods if m.method_name == chosen_method),
        None,
    )
    eff_structural = structural_score if structural_score is not None else matched_struct

    now = datetime.now(timezone.utc)
    record = ChunkingSelectionRecord(
        document_id=document_id,
        selected_method=chosen_method,
        selected_method_label=method_label,
        selection_type=request.selection_type,
        quality_score=quality_score,
        weighted_selection_score=weighted_selection_score,
        relevance_score=relevance_score,
        structural_score=eff_structural,
        relevance_weight=rel_w,
        structural_weight=str_w,
        selection_basis=selection_basis if not override_method or weighted_selection_score is not None else selection_basis,
        selection_status=sel_status,  # type: ignore[arg-type]
        selected_at=now,
        evaluation_fingerprint=evaluation.chunks_fingerprint,
        method_chunks_fingerprint=method_fp,
        active_index_method=chosen_method,
        active_index_vector_count=vec_count,
        embedding_model=settings.embedding_model_name,
        embedding_dimension=dim,
        backup_available=backup_ok,
    )
    _save_selection_record(settings.chunk_outputs_path, record)
    try:
        from app.db.database import upsert_chunking_selection

        upsert_chunking_selection(settings.sqlite_db_file, record)
    except Exception as exc:
        logger.warning("SQLite selection sync skipped for '%s': %s", document_id, exc)

    action_text = (
        f"rebuilt active text FAISS index ({vec_count} vectors)"
        if embedding_action == "rebuilt"
        else f"reused existing up-to-date active text FAISS index ({vec_count} vectors)"
    )
    status_msg = f"Active chunking method set to {method_label} ({selection_basis}); {action_text}."
    if sel_status == "insufficient_evidence_fallback":
        status_msg = (
            f"Evaluation had insufficient evidence; applied documented safe fallback '{method_label}' "
            f"and {action_text}."
        )

    active_dir = get_active_text_dir(settings.vector_store_path, document_id)
    logger.info("Chunking selection persisted for '%s': %s", document_id, status_msg)

    return ChunkingSelectionResponse(
        **record.model_dump(),
        embedding_status=embedding_action,  # type: ignore[arg-type]
        is_stale=False,
        stale_reason=None,
        status_message=status_msg,
        active_index_path=str(active_dir.relative_to(settings.vector_store_path)),
    )


def auto_select_best_chunking_method(
    document_id: str,
    settings: Settings,
    refresh: bool = False,
) -> ChunkingSelectionResponse:
    """Evaluate all 8 chunking methods (45% relevance + 55% structural), select winner, and build active FAISS index."""
    structural_eval = evaluate_document_chunking(document_id=document_id, settings=settings)
    if (
        structural_eval.recommendation.status == "insufficient_evidence"
        or not structural_eval.recommendation.recommended_method
    ):
        return select_chunking_method(
            document_id=document_id,
            request=ChunkingSelectionRequest(selection_type="recommended", allow_fallback=True),
            settings=settings,
        )

    from app.schemas.evaluation import RelevanceEvaluationRequest
    from app.services.relevance_evaluator import evaluate_chunking_relevance

    rel_eval = evaluate_chunking_relevance(
        document_id=document_id,
        settings=settings,
        request=RelevanceEvaluationRequest(
            top_k=settings.relevance_eval_top_k,
            refresh=refresh,
            evaluation_mode="fast_local",
        ),
    )

    winner_method = rel_eval.best_method_by_selection or structural_eval.recommendation.recommended_method
    winner_row = next(
        (m for m in rel_eval.methods if m.method_name == winner_method),
        None,
    )
    rel_pct = round(rel_eval.relevance_weight * 100)
    str_pct = round(rel_eval.structural_weight * 100)

    return select_chunking_method(
        document_id=document_id,
        request=ChunkingSelectionRequest(
            selection_type="recommended",
            method=winner_method,
            allow_fallback=True,
        ),
        settings=settings,
        weighted_selection_score=winner_row.weighted_selection_score if winner_row else None,
        relevance_score=winner_row.context_relevance_score_pct if winner_row else None,
        structural_score=winner_row.overall_quality_score if winner_row else structural_eval.recommendation.recommended_score,
        relevance_weight=rel_eval.relevance_weight,
        structural_weight=rel_eval.structural_weight,
        selection_basis=f"PDF Chunking Selection Score ({rel_pct}% Context Relevance + {str_pct}% Structural Quality)",
    )


def _assert_document_exists(document_id: str, settings: Settings) -> None:
    chunk_summary = get_document_chunk_dir(settings.chunk_outputs_path, document_id) / "summary.json"
    classified_file = settings.extracted_storage_path / "classified" / f"{document_id}.json"
    meta_file = settings.extracted_storage_path / "metadata" / f"{document_id}.json"
    if not chunk_summary.is_file() and not classified_file.is_file() and not meta_file.is_file():
        raise FileNotFoundError(f"Document '{document_id}' not found.")


def get_chunking_selection_status(
    document_id: str,
    settings: Settings,
) -> ChunkingSelectionStatusResponse:
    """Inspect active chunking selection and index currency/staleness for a document."""
    _assert_document_exists(document_id, settings)
    record = load_selection_record(settings.chunk_outputs_path, document_id)
    if record is None:
        return ChunkingSelectionStatusResponse(
            document_id=document_id,
            has_selection=False,
            selection_status="unselected",
            embedding_status="unselected",
            is_stale=False,
            status_message="No active chunking method selected yet. Accept the recommended method or choose manually.",
        )

    doc_chunk_dir = get_document_chunk_dir(settings.chunk_outputs_path, document_id)
    current_eval_fp = compute_chunks_fingerprint(doc_chunk_dir, EvaluationWeights())
    current_method_fp = compute_method_chunks_fingerprint(doc_chunk_dir, record.selected_method)

    active_dir = get_active_text_dir(settings.vector_store_path, document_id)
    manifest = _load_manifest(active_dir)
    index_exists = (active_dir / "index.faiss").is_file() and (active_dir / "metadata.json").is_file()

    is_stale = False
    stale_reason: Optional[str] = None
    sel_status = record.selection_status
    emb_status = "ready"

    if not index_exists or manifest is None:
        is_stale = True
        sel_status = "stale"
        emb_status = "missing"
        stale_reason = "Active text FAISS index is missing and needs to be built."
    elif manifest.chunking_method != record.selected_method:
        is_stale = True
        sel_status = "stale"
        emb_status = "stale"
        stale_reason = (
            f"Active FAISS index was built with '{manifest.chunking_method}', "
            f"which does not match selected '{record.selected_method}'."
        )
    elif (
        manifest.method_chunks_fingerprint != current_method_fp
        or record.evaluation_fingerprint != current_eval_fp
    ):
        is_stale = True
        sel_status = "stale"
        emb_status = "stale"
        stale_reason = (
            "Underlying chunk outputs changed after selection; re-apply selection or rebuild the active index."
        )

    backup_exists = (get_active_text_backup_dir(settings.vector_store_path, document_id) / "index.faiss").is_file()
    sel_mode_label = (
        "Automatically selected for RAG"
        if record.selection_type == "recommended"
        else f"{record.selection_type}"
    )
    status_message = (
        stale_reason
        if is_stale and stale_reason
        else f"Active method: {record.selected_method_label} ({sel_mode_label}, {record.active_index_vector_count} text vectors ready)."
    )

    return ChunkingSelectionStatusResponse(
        document_id=record.document_id,
        has_selection=True,
        selected_method=record.selected_method,
        selected_method_label=record.selected_method_label,
        selection_type=record.selection_type,
        quality_score=record.quality_score,
        weighted_selection_score=record.weighted_selection_score,
        relevance_score=record.relevance_score,
        structural_score=record.structural_score,
        relevance_weight=record.relevance_weight,
        structural_weight=record.structural_weight,
        selection_basis=record.selection_basis,
        selection_status=sel_status,  # type: ignore[arg-type]
        selected_at=record.selected_at,
        evaluation_fingerprint=record.evaluation_fingerprint,
        method_chunks_fingerprint=record.method_chunks_fingerprint,
        active_index_method=record.active_index_method,
        active_index_vector_count=record.active_index_vector_count,
        embedding_model=record.embedding_model,
        embedding_dimension=record.embedding_dimension,
        backup_available=backup_exists or record.backup_available,
        embedding_status=emb_status,  # type: ignore[arg-type]
        is_stale=is_stale,
        stale_reason=stale_reason,
        status_message=status_message,
        active_index_path=str(active_dir.relative_to(settings.vector_store_path)),
    )
