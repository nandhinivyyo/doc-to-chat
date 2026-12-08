from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, model_serializer

from app.schemas.search import SemanticSearchRequest


class RagChatRequest(SemanticSearchRequest):
    """Request payload for Phase 8 RAG question answering.

    Inherits query validation (non-empty, non-whitespace) and top_k bounds (1..20, default 5)
    from Phase 7 SemanticSearchRequest.
    """

    search_all_documents: bool = False
    document_ids: Optional[List[str]] = None


class RagSourceReference(BaseModel):
    """Grounded document source reference returned alongside a Gemini answer."""

    rank: int
    score: float
    page: int
    chunk_id: str
    content_type: Literal["text", "table", "image"]
    chunking_method: str
    section_heading: Optional[str] = None
    document_id: Optional[str] = None
    document_name: Optional[str] = None

    @model_serializer(mode="wrap")
    def _serialize_preserving_backwards_compat(self, handler: Any) -> Dict[str, Any]:
        data: Dict[str, Any] = handler(self)
        if data.get("document_id") is None:
            data.pop("document_id", None)
        if data.get("document_name") is None:
            data.pop("document_name", None)
        return data


class RagTableAttachment(BaseModel):
    """Complete structured table extracted from the document for direct UI rendering."""

    table_id: str
    table_number: Optional[str] = None
    caption: Optional[str] = None
    page_number: int
    page_range: Optional[str] = None
    section_heading: Optional[str] = None
    document_id: Optional[str] = None
    document_name: Optional[str] = None
    headers: List[str] = Field(default_factory=list)
    rows: List[List[str]] = Field(default_factory=list)
    footnotes: List[str] = Field(default_factory=list)
    markdown: Optional[str] = None


class RagImageAttachment(BaseModel):
    """Extracted content image and enriched metadata for direct UI rendering."""

    image_id: str
    image_url: str
    caption: Optional[str] = None
    exhibit_label: Optional[str] = None
    page_number: int
    section_heading: Optional[str] = None
    document_id: Optional[str] = None
    document_name: Optional[str] = None
    nearby_text: Optional[str] = None
    ocr_text: Optional[str] = None
    component_labels: List[str] = Field(default_factory=list)
    width: int = 0
    height: int = 0
    score: Optional[float] = None
    match_type: Optional[str] = None


class ImageSearchResponse(BaseModel):
    """Response payload for POST /api/documents/{document_id}/images/search."""

    query: str
    top_k: int
    document_id: str
    model: str
    total_found: int
    results: List[RagImageAttachment] = Field(default_factory=list)


class RagChatResponse(BaseModel):
    """Response payload for multimodal RAG chatbot queries."""

    query: str
    answer: str
    sources: List[RagSourceReference] = Field(default_factory=list)
    tables: List[RagTableAttachment] = Field(default_factory=list)
    images: List[RagImageAttachment] = Field(default_factory=list)
    retrieved_chunks: int
    model: str
    active_chunking_method: Optional[str] = None
    selection_type: Optional[str] = None
