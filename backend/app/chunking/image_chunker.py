import logging
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from app.classification.spatial_enricher import enrich_images_with_spatial_metadata
from app.schemas.chunking import ChunkItem
from app.schemas.classification import ClassifiedImageItem, ClassifiedTextItem

logger = logging.getLogger(__name__)


def create_image_chunks(
    images: List[ClassifiedImageItem],
    clean_text_items: List[ClassifiedTextItem],
    extracted_root: Path,
    document_id: str,
    document_name: str,
) -> Tuple[List[ChunkItem], List[str]]:
    """Create image chunks exclusively for meaningful non-decorative Phase 3 images."""
    chunks: List[ChunkItem] = []
    warnings: List[str] = []

    needs_enrichment = any(
        not img.is_decorative
        and img.caption is None
        and img.exhibit_label is None
        and img.section_heading is None
        for img in images
    )
    resolved_images = (
        enrich_images_with_spatial_metadata(
            images=images,
            text_items=clean_text_items,
            extracted_root=extracted_root,
            run_ocr_if_needed=False,
        )
        if needs_enrichment
        else images
    )

    chunk_num = 1
    for img in resolved_images:
        if img.is_decorative:
            continue

        image_file = extracted_root / img.image_path
        if not image_file.is_file():
            msg = f"Skipped missing image file '{img.image_path}' ({img.image_id}, page {img.page})."
            logger.warning(msg)
            warnings.append(msg)
            continue

        section_heading = img.section_heading
        caption = img.caption
        exhibit_label = img.exhibit_label
        nearby_text = img.nearby_text

        lines = [
            f"Image {img.image_id} (Page {img.page})",
            f"Source: {document_name}",
            f"File: {img.image_path} ({img.width}x{img.height} {img.image_format})",
        ]
        if exhibit_label:
            lines.append(f"Label: {exhibit_label}")
        if caption:
            lines.append(f"Caption: {caption}")
        if section_heading and section_heading != caption:
            lines.append(f"Section: {section_heading}")
        if img.component_labels:
            lines.append("Diagram Components: " + ", ".join(img.component_labels))
        if nearby_text:
            lines.append(f"Nearby Text: {nearby_text}")
        if img.ocr_text:
            lines.append(f"OCR Text: {img.ocr_text}")

        chunks.append(
            ChunkItem(
                chunk_id=f"image_chunk_{chunk_num:03d}",
                document_id=document_id,
                page=img.page,
                content_type="image",
                chunking_method="image_metadata",
                content="\n".join(lines),
                metadata={
                    "document_name": document_name,
                    "document_id": document_id,
                    "image_id": img.image_id,
                    "page_number": img.page,
                    "image_path": img.image_path,
                    "image_url": img.image_url,
                    "image_format": img.image_format,
                    "width": img.width,
                    "height": img.height,
                    "bbox": img.bbox,
                    "caption": caption,
                    "exhibit_label": exhibit_label,
                    "section_heading": section_heading,
                    "nearby_text": nearby_text,
                    "component_labels": list(img.component_labels or []),
                    "is_composite_diagram": bool(img.is_composite_diagram),
                    "is_decorative": img.is_decorative,
                    "caption_context": caption,
                    "ocr_text": img.ocr_text,
                },
            )
        )
        chunk_num += 1

    return chunks, warnings
