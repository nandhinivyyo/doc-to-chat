from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class OutlineSection(BaseModel):
    """Structured section summary extracted from clean document text."""

    section_heading: str
    page_start: int
    page_end: int
    representative_text: str


class OutlineTableEntry(BaseModel):
    """Enriched table inventory entry stored inside outline.json."""

    table_id: str
    table_number: Optional[str] = None
    caption: Optional[str] = None
    page: int
    section_heading: Optional[str] = None
    headers: List[str] = Field(default_factory=list)
    row_count: int = 0
    col_count: int = 0
    bbox: Optional[List[float]] = None


class OutlineImageEntry(BaseModel):
    """Enriched non-decorative image inventory entry stored inside outline.json."""

    image_id: str
    document_id: str
    page_number: int
    image_path: str
    image_url: str
    bbox: Optional[List[float]] = None
    caption: Optional[str] = None
    exhibit_label: Optional[str] = None
    section_heading: Optional[str] = None
    nearby_text: Optional[str] = None
    is_decorative: bool = False
    ocr_text: Optional[str] = None


class DocumentOutline(BaseModel):
    """Structured outline artifact for a processed PDF document."""

    document_id: str
    document_name: str
    document_title: Optional[str] = None
    total_pages: int
    created_at: datetime
    sections: List[OutlineSection] = Field(default_factory=list)
    table_inventory: List[OutlineTableEntry] = Field(default_factory=list)
    image_inventory: List[OutlineImageEntry] = Field(default_factory=list)
