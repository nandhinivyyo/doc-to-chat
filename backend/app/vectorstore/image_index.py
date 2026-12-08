import json
import logging
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import faiss

from app.classification.classifier import classify_document
from app.classification.spatial_enricher import enrich_images_with_spatial_metadata
from app.classification.storage import load_classified_document
from app.core.config import Settings
from app.embeddings.embedder import embed_texts
from app.embeddings.pipeline import get_document_vector_dir
from app.schemas.classification import ClassifiedDocumentResponse, ClassifiedImageItem
from app.schemas.embeddings import VectorMetadataItem
from app.vectorstore.faiss_store import (
    build_and_save_faiss_index,
    load_faiss_index_and_metadata,
)

logger = logging.getLogger(__name__)


def extract_cross_references_for_images(
    classified: ClassifiedDocumentResponse,
) -> Dict[str, List[str]]:
    """Collect document-grounded cross-reference snippets for labeled figures/exhibits."""
    refs: Dict[str, List[str]] = {}
    labeled_images = [
        img for img in classified.images if not img.is_decorative and img.exhibit_label
    ]
    if not labeled_images:
        return refs

    for img in labeled_images:
        label = (img.exhibit_label or "").strip()
        if not label or img.image_id in refs:
            continue
        pattern = re.compile(rf"\b{re.escape(label)}\b", re.IGNORECASE)
        matched_snippets: List[str] = []

        for tbl in classified.tables:
            for row in tbl.rows:
                row_text = " | ".join(cell.strip() for cell in row if cell.strip())
                if pattern.search(row_text) and row_text not in matched_snippets:
                    matched_snippets.append(row_text)

        for item in classified.text:
            if item.is_boilerplate or item.page == img.page:
                continue
            cleaned = re.sub(r"\s+", " ", item.text or "").strip()
            if cleaned and pattern.search(cleaned):
                snippet = cleaned[:240]
                if snippet not in matched_snippets:
                    matched_snippets.append(snippet)

        # Also link sibling mitigation/section descriptions sharing distinctive caption terms
        if matched_snippets:
            refs[img.image_id] = matched_snippets[:4]

    return refs


def build_image_descriptor(
    img: ClassifiedImageItem,
    cross_references: Optional[List[str]] = None,
) -> str:
    """Build a searchable textual descriptor from an image's metadata (never raw pixels)."""
    lines: List[str] = [
        f"Image ID: {img.image_id}",
        f"Page: {img.page}",
    ]
    if img.exhibit_label:
        lines.append(f"Exhibit Label: {img.exhibit_label}")
    if img.caption:
        lines.append(f"Caption: {img.caption}")
    if img.section_heading and img.section_heading != img.caption:
        lines.append(f"Section: {img.section_heading}")
    if img.component_labels:
        lines.append("Diagram Components: " + ", ".join(img.component_labels))
    if img.nearby_text:
        lines.append(f"Nearby Text: {img.nearby_text}")
    if img.ocr_text:
        lines.append(f"OCR Text: {img.ocr_text}")
    if cross_references:
        lines.append("Cross-References: " + " ; ".join(cross_references))
    return "\n".join(lines)


def _load_enriched_classified_images(
    document_id: str,
    settings: Settings,
) -> ClassifiedDocumentResponse:
    extracted_root = settings.extracted_storage_path
    try:
        classified = load_classified_document(extracted_root, document_id)
    except FileNotFoundError:
        classified = classify_document(document_id=document_id, settings=settings)

    needs_enrichment = any(
        not img.is_decorative
        and img.caption is None
        and img.exhibit_label is None
        and img.section_heading is None
        for img in classified.images
    )
    if needs_enrichment and classified.images:
        enriched = enrich_images_with_spatial_metadata(
            classified.images,
            classified.text,
            extracted_root=extracted_root,
            run_ocr_if_needed=False,
        )
        classified = classified.model_copy(update={"images": enriched})
    return classified


def build_and_save_image_index(
    document_id: str,
    settings: Settings,
) -> Tuple[int, Path]:
    """Embed non-decorative image descriptors into vector_store/<doc_id>/images/index.faiss.

    Never alters existing text or table FAISS indexes.
    """
    classified = _load_enriched_classified_images(document_id, settings)
    meaningful_images = [img for img in classified.images if not img.is_decorative]

    doc_vector_dir = get_document_vector_dir(settings.vector_store_path, document_id)
    images_dir = doc_vector_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)

    if not meaningful_images:
        empty_meta = images_dir / "metadata.json"
        empty_meta.write_text("[]", encoding="utf-8")
        return 0, empty_meta

    cross_refs_map = extract_cross_references_for_images(classified)
    descriptors = [
        build_image_descriptor(img, cross_refs_map.get(img.image_id))
        for img in meaningful_images
    ]

    vectors, dim = embed_texts(
        texts=descriptors,
        model_name=settings.embedding_model_name,
        batch_size=settings.embedding_batch_size,
        normalize=True,
    )

    meta_items: List[VectorMetadataItem] = []
    for vec_idx, (img, desc) in enumerate(zip(meaningful_images, descriptors)):
        meta_items.append(
            VectorMetadataItem(
                vector_index=vec_idx,
                embedding_id=f"emb_img_{img.image_id}",
                chunk_id=img.image_id,
                document_id=document_id,
                content_type="image",
                chunking_method="image_metadata",
                page=img.page,
                section_heading=img.section_heading,
                text=desc,
                embedding_model=settings.embedding_model_name,
                embedding_dimension=dim,
                metadata={
                    "image_id": img.image_id,
                    "image_url": img.image_url,
                    "image_path": img.image_path,
                    "page_number": img.page,
                    "caption": img.caption,
                    "exhibit_label": img.exhibit_label,
                    "section_heading": img.section_heading,
                    "nearby_text": img.nearby_text,
                    "ocr_text": img.ocr_text,
                    "width": img.width,
                    "height": img.height,
                    "is_decorative": False,
                    "component_labels": list(img.component_labels or []),
                    "is_composite_diagram": bool(img.is_composite_diagram),
                    "cross_references": cross_refs_map.get(img.image_id, []),
                },
            )
        )

    index_path, metadata_path = build_and_save_faiss_index(vectors, meta_items, images_dir)

    # Also build child-component FAISS index mapping diagram labels/captions back to parent_image_id
    child_texts: List[str] = []
    child_meta: List[VectorMetadataItem] = []
    child_idx = 0
    for img in meaningful_images:
        parent_context_prefix = f"{img.exhibit_label or ''} {img.caption or ''}".strip()
        child_entries: List[Tuple[str, str]] = []
        if img.caption:
            child_entries.append(("caption", img.caption))
        for label in img.component_labels or []:
            child_entries.append(("component_label", f"{label} ({parent_context_prefix})" if parent_context_prefix else label))
        if img.ocr_text:
            child_entries.append(("ocr_text", f"{img.ocr_text} ({parent_context_prefix})" if parent_context_prefix else img.ocr_text))
        for ref in cross_refs_map.get(img.image_id, []):
            child_entries.append(("cross_reference", ref))

        for kind, text_val in child_entries:
            child_texts.append(text_val)
            child_meta.append(
                VectorMetadataItem(
                    vector_index=child_idx,
                    embedding_id=f"emb_img_child_{img.image_id}_{child_idx}",
                    chunk_id=img.image_id,
                    document_id=document_id,
                    content_type="image",
                    chunking_method="image_child_metadata",
                    page=img.page,
                    section_heading=img.section_heading,
                    text=text_val,
                    embedding_model=settings.embedding_model_name,
                    embedding_dimension=dim,
                    metadata={
                        "parent_image_id": img.image_id,
                        "child_kind": kind,
                        "document_name": img.document_name,
                        "caption": img.caption,
                        "exhibit_label": img.exhibit_label,
                    },
                )
            )
            child_idx += 1

    if child_texts:
        child_vectors, _ = embed_texts(
            texts=child_texts,
            model_name=settings.embedding_model_name,
            batch_size=settings.embedding_batch_size,
            normalize=True,
        )
        build_and_save_faiss_index(child_vectors, child_meta, images_dir / "children")
    loaded_index, loaded_meta = load_faiss_index_and_metadata(images_dir)
    if int(loaded_index.ntotal) != len(loaded_meta):
        raise ValueError("Image FAISS index count mismatch after save.")

    logger.info(
        "Built image FAISS index for '%s': vectors=%d (dim=%d) -> %s",
        document_id,
        len(loaded_meta),
        dim,
        index_path,
    )
    return len(loaded_meta), metadata_path


def load_or_build_image_index(
    document_id: str,
    settings: Settings,
) -> Tuple[faiss.Index, List[VectorMetadataItem]]:
    """Load images/index.faiss if present, or build it cleanly without touching text/table indexes."""
    images_dir = get_document_vector_dir(settings.vector_store_path, document_id) / "images"
    index_path = images_dir / "index.faiss"
    metadata_path = images_dir / "metadata.json"

    if index_path.is_file() and metadata_path.is_file():
        try:
            raw_meta = json.loads(metadata_path.read_text(encoding="utf-8"))
            if isinstance(raw_meta, list):
                return load_faiss_index_and_metadata(images_dir)
        except Exception:
            pass

    count, _ = build_and_save_image_index(document_id, settings)
    if count == 0:
        raise FileNotFoundError(f"No meaningful non-decorative images found for '{document_id}'.")
    return load_faiss_index_and_metadata(images_dir)


def load_child_image_index(
    document_id: str,
    settings: Settings,
) -> Optional[Tuple[faiss.Index, List[VectorMetadataItem]]]:
    """Load child-to-parent diagram component FAISS index when present."""
    children_dir = get_document_vector_dir(settings.vector_store_path, document_id) / "images" / "children"
    if not (children_dir / "index.faiss").is_file() or not (children_dir / "metadata.json").is_file():
        return None
    try:
        return load_faiss_index_and_metadata(children_dir)
    except Exception:
        return None
