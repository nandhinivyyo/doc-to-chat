import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from app.chunking.image_chunker import create_image_chunks
from app.chunking.storage import get_document_chunk_dir, load_chunk_summary
from app.chunking.table_chunker import create_table_chunks
from app.classification.spatial_enricher import (
    enrich_images_with_spatial_metadata,
    enrich_tables_with_spatial_metadata,
)
from app.classification.storage import load_classified_document, save_classified_document
from app.core.config import Settings
from app.schemas.classification import ClassifiedDocumentResponse, ClassifiedTextItem
from app.schemas.outline import (
    DocumentOutline,
    OutlineImageEntry,
    OutlineSection,
    OutlineTableEntry,
)

logger = logging.getLogger(__name__)

_MAX_REPRESENTATIVE_CHARS = 450
_CAPTION_ONLY_RE = re.compile(
    r"^\s*(?:Table|Exhibit|Figure|Fig\.)\s+[A-Za-z0-9]+(?:[.\-][A-Za-z0-9]+)*\b",
    re.IGNORECASE,
)


def get_outline_file_path(extracted_root: Path, document_id: str) -> Path:
    """Return canonical path for a document's structured outline artifact."""
    return extracted_root / "outlines" / f"{document_id}.json"


def _extract_document_title(clean_items: List[ClassifiedTextItem]) -> Optional[str]:
    """Derive document title from leading Page 1 heading blocks when available."""
    page1_headings: List[str] = []
    seen: set[str] = set()
    for item in clean_items:
        if item.page != 1:
            break
        heading = (item.section_heading or "").strip()
        text = re.sub(r"\s+", " ", item.text or "").strip()
        if not heading or not text:
            continue
        # Opening document title blocks are short standalone headings on Page 1 before body sections
        if len(text) <= 90 and text == heading and text.lower() not in {"introduction", "overview", "abstract"}:
            norm = text.lower()
            if norm not in seen:
                seen.add(norm)
                page1_headings.append(text)
        elif page1_headings:
            break

    if not page1_headings:
        return None
    return " ".join(page1_headings)


def _trim_representative_text(parts: List[str], max_chars: int = _MAX_REPRESENTATIVE_CHARS) -> str:
    combined = re.sub(r"\s+", " ", " ".join(parts)).strip()
    if len(combined) <= max_chars:
        return combined
    cutoff = combined[:max_chars].rsplit(" ", 1)[0].strip()
    return (cutoff or combined[:max_chars].strip()) + "..."


def generate_document_outline(classified: ClassifiedDocumentResponse) -> DocumentOutline:
    """Build a clean, deduplicated DocumentOutline from Phase 3 classified content."""
    clean_items = [
        item for item in classified.text if not item.is_boilerplate and item.text and item.text.strip()
    ]
    doc_title = _extract_document_title(clean_items)

    # Track table/image caption strings so outline sections stay focused on prose
    known_captions = {
        re.sub(r"\s+", " ", cap).strip().lower()
        for cap in (
            *(t.caption for t in classified.tables if t.caption),
            *(img.caption for img in classified.images if not img.is_decorative and img.caption),
        )
    }

    sections: List[OutlineSection] = []
    grouped: List[Dict[str, object]] = []
    current_group: Optional[Dict[str, object]] = None
    seen_snippets: set[str] = set()

    for item in clean_items:
        raw_text = re.sub(r"\s+", " ", item.text).strip()
        if not raw_text:
            continue

        norm_text = raw_text.lower()
        if norm_text in known_captions:
            continue
        if _CAPTION_ONLY_RE.match(raw_text) and len(raw_text) <= 140:
            continue
        if re.match(r"^\s*\d+\s+[A-Za-z]", raw_text):
            # Skip numbered bibliographic footnote blocks from representative prose summaries
            continue

        heading = (item.section_heading or "").strip() or f"Page {item.page}"
        if doc_title and raw_text == heading and raw_text in doc_title:
            # Skip standalone title lines already captured in document_title
            continue
        # Strip redundant leading heading if text starts directly with it
        snippet = raw_text
        if snippet.lower().startswith(heading.lower()):
            trimmed = snippet[len(heading) :].strip(" :-–—")
            snippet = trimmed or snippet

        snippet_key = f"{heading.lower()}::{snippet.lower()}"
        if snippet_key in seen_snippets:
            continue
        seen_snippets.add(snippet_key)

        if current_group and current_group["heading"] == heading:
            current_group["page_end"] = max(int(current_group["page_end"]), item.page)
            parts = current_group["parts"]
            assert isinstance(parts, list)
            parts.append(snippet)
        else:
            current_group = {
                "heading": heading,
                "page_start": item.page,
                "page_end": item.page,
                "parts": [snippet],
            }
            grouped.append(current_group)

    for grp in grouped:
        parts = grp["parts"]
        assert isinstance(parts, list)
        rep_text = _trim_representative_text(parts)
        if not rep_text:
            continue
        sections.append(
            OutlineSection(
                section_heading=str(grp["heading"]),
                page_start=int(grp["page_start"]),
                page_end=int(grp["page_end"]),
                representative_text=rep_text,
            )
        )

    table_inventory = [
        OutlineTableEntry(
            table_id=t.table_id,
            table_number=t.table_number,
            caption=t.caption,
            page=t.page,
            section_heading=t.section_heading,
            headers=t.headers,
            row_count=len(t.rows),
            col_count=len(t.headers),
            bbox=t.bbox,
        )
        for t in classified.tables
    ]

    image_inventory = [
        OutlineImageEntry(
            image_id=img.image_id,
            document_id=img.document_id,
            page_number=img.page,
            image_path=img.image_path,
            image_url=img.image_url,
            bbox=img.bbox,
            caption=img.caption,
            exhibit_label=img.exhibit_label,
            section_heading=img.section_heading,
            nearby_text=img.nearby_text,
            is_decorative=False,
            ocr_text=img.ocr_text,
        )
        for img in classified.images
        if not img.is_decorative
    ]

    return DocumentOutline(
        document_id=classified.document_id,
        document_name=classified.document_name,
        document_title=doc_title,
        total_pages=classified.total_pages,
        created_at=datetime.now(timezone.utc),
        sections=sections,
        table_inventory=table_inventory,
        image_inventory=image_inventory,
    )


def save_document_outline(extracted_root: Path, outline: DocumentOutline) -> Path:
    """Persist structured outline JSON inside extracted_data/outlines/."""
    target = get_outline_file_path(extracted_root, outline.document_id)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(outline.model_dump(mode="json"), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return target


def load_document_outline(extracted_root: Path, document_id: str) -> DocumentOutline:
    """Load persisted document outline JSON."""
    target = get_outline_file_path(extracted_root, document_id)
    if not target.is_file():
        raise FileNotFoundError(f"Outline for document '{document_id}' not found.")
    raw = json.loads(target.read_text(encoding="utf-8"))
    return DocumentOutline.model_validate(raw)


def _refresh_existing_table_and_image_chunks(
    classified: ClassifiedDocumentResponse,
    settings: Settings,
) -> None:
    """Update Phase 4 tables.json and images.json if chunk_outputs already exists, leaving text chunks untouched."""
    chunk_dir = get_document_chunk_dir(settings.chunk_outputs_path, classified.document_id)
    summary_file = chunk_dir / "summary.json"
    if not summary_file.is_file():
        return

    clean_text = [
        item for item in classified.text if not item.is_boilerplate and item.text.strip()
    ]
    table_chunks, _ = create_table_chunks(
        tables=classified.tables,
        document_id=classified.document_id,
        document_name=classified.document_name,
    )
    image_chunks, _ = create_image_chunks(
        images=classified.images,
        clean_text_items=clean_text,
        extracted_root=settings.extracted_storage_path,
        document_id=classified.document_id,
        document_name=classified.document_name,
    )

    (chunk_dir / "tables.json").write_text(
        json.dumps([c.model_dump(mode="json") for c in table_chunks], indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    (chunk_dir / "images.json").write_text(
        json.dumps([c.model_dump(mode="json") for c in image_chunks], indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    summary = load_chunk_summary(settings.chunk_outputs_path, classified.document_id)
    updated_summary = summary.model_copy(
        update={
            "table_chunks_count": len(table_chunks),
            "image_chunks_count": len(image_chunks),
        }
    )
    summary_file.write_text(
        json.dumps(updated_summary.model_dump(mode="json"), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def regenerate_document_metadata_and_outline(
    document_id: str,
    settings: Settings,
    run_ocr_if_needed: bool = False,
) -> DocumentOutline:
    """Safely enrich metadata and regenerate outline.json for an already-processed document.

    Does not re-extract PDF images, overwrite raw extracted files, or alter text chunks/FAISS indexes.
    """
    extracted_root = settings.extracted_storage_path
    try:
        classified = load_classified_document(extracted_root, document_id)
    except FileNotFoundError:
        from app.classification.classifier import classify_document

        classified = classify_document(
            document_id=document_id,
            settings=settings,
            run_image_ocr_if_needed=run_ocr_if_needed,
        )
        return load_document_outline(extracted_root, document_id)

    enriched_tables = enrich_tables_with_spatial_metadata(classified.tables, classified.text)
    enriched_images = enrich_images_with_spatial_metadata(
        classified.images,
        classified.text,
        extracted_root=extracted_root,
        run_ocr_if_needed=run_ocr_if_needed,
        ocr_engine=settings.ocr_engine,
    )

    updated = classified.model_copy(
        update={
            "tables": enriched_tables,
            "images": enriched_images,
        }
    )
    save_classified_document(extracted_root, updated)

    outline = generate_document_outline(updated)
    save_document_outline(extracted_root, outline)
    _refresh_existing_table_and_image_chunks(updated, settings)

    logger.info(
        "Regenerated spatial metadata & outline for '%s': sections=%d, tables=%d, images=%d",
        document_id,
        len(outline.sections),
        len(outline.table_inventory),
        len(outline.image_inventory),
    )
    return outline
