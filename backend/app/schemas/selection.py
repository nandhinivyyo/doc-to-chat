from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

from app.schemas.chunking import ALL_CHUNKING_METHODS


class ChunkingSelectionRequest(BaseModel):
    """Request payload for POST /api/documents/{document_id}/chunking/select."""

    selection_type: Literal["recommended", "manual"]
    method: Optional[str] = None
    allow_fallback: bool = False

    @field_validator("method")
    @classmethod
    def validate_method(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if cleaned not in ALL_CHUNKING_METHODS:
            allowed = ", ".join(ALL_CHUNKING_METHODS)
            raise ValueError(
                f"Unsupported chunking method '{value}'. Must be one of: {allowed}."
            )
        return cleaned


class ChunkingSelectionRecord(BaseModel):
    """Persisted document chunking selection state (selection.json)."""

    document_id: str
    selected_method: str
    selected_method_label: str
    selection_type: Literal["recommended", "manual"]
    quality_score: Optional[float] = None
    weighted_selection_score: Optional[float] = None
    relevance_score: Optional[float] = None
    structural_score: Optional[float] = None
    relevance_weight: float = 0.45
    structural_weight: float = 0.55
    selection_basis: Optional[str] = None
    selection_status: Literal["active", "stale", "insufficient_evidence_fallback"] = "active"
    selected_at: datetime
    evaluation_fingerprint: str
    method_chunks_fingerprint: str
    active_index_method: str
    active_index_vector_count: int
    embedding_model: str
    embedding_dimension: int = 0
    backup_available: bool = False


class ChunkingSelectionResponse(ChunkingSelectionRecord):
    """API response for GET and POST /api/documents/{document_id}/chunking/selection."""

    embedding_status: Literal["ready", "rebuilt", "reused", "stale", "missing"]
    is_stale: bool = False
    stale_reason: Optional[str] = None
    status_message: str
    active_index_path: str
    has_selection: bool = True
    requires_reindexing_on_switch: bool = True


class ChunkingSelectionStatusResponse(BaseModel):
    """API response for GET /api/documents/{document_id}/chunking/selection when selected or unset."""

    document_id: str
    has_selection: bool
    selected_method: Optional[str] = None
    selected_method_label: Optional[str] = None
    selection_type: Optional[Literal["recommended", "manual"]] = None
    quality_score: Optional[float] = None
    weighted_selection_score: Optional[float] = None
    relevance_score: Optional[float] = None
    structural_score: Optional[float] = None
    relevance_weight: float = 0.45
    structural_weight: float = 0.55
    selection_basis: Optional[str] = None
    selection_status: Literal["unselected", "active", "stale", "insufficient_evidence_fallback"] = "unselected"
    selected_at: Optional[datetime] = None
    evaluation_fingerprint: Optional[str] = None
    method_chunks_fingerprint: Optional[str] = None
    active_index_method: Optional[str] = None
    active_index_vector_count: int = 0
    embedding_model: Optional[str] = None
    embedding_dimension: int = 0
    backup_available: bool = False
    embedding_status: Literal["unselected", "ready", "rebuilt", "reused", "stale", "missing"] = "unselected"
    is_stale: bool = False
    stale_reason: Optional[str] = None
    status_message: str
    active_index_path: Optional[str] = None


class ActiveIndexManifest(BaseModel):
    """Metadata stored inside vector_store/<document_id>/active_text/index_manifest.json."""

    document_id: str
    chunking_method: str
    evaluation_fingerprint: str
    method_chunks_fingerprint: str
    vector_count: int
    embedding_model: str
    embedding_dimension: int
    built_at: datetime
    previous_method: Optional[str] = None
