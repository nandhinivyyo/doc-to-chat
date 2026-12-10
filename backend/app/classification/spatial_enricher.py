import logging
import re
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from app.extraction.ocr_processor import ocr_image_bytes
from app.schemas.classification import (
    ClassifiedImageItem,
    ClassifiedTableItem,
    ClassifiedTextItem,
)

logger = logging.getLogger(__name__)

_TABLE_CAPTION_RE = re.compile(
    r"^\s*(Table\s+[A-Za-z0-9]+(?:[.\-][A-Za-z0-9]+)*)\b(?:[:.\-\u2013\u2014]|\s|$)",
    re.IGNORECASE,
)

_IMAGE_CAPTION_RE = re.compile(
    r"^\s*((?:Exhibit|Figure|Fig\.?|Diagram|Photo|Plate|Chart|Image)\s+[A-Za-z0-9]+(?:[.\-][A-Za-z0-9]+)*)\b",
    re.IGNORECASE,
)

_FOOTNOTE_LINE_RE = re.compile(r"^\s*\d+\s+[A-Za-z]")


def _norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _horizontal_overlap(box_a: List[float], box_b: List[float]) -> float:
    x0 = max(box_a[0], box_b[0])
    x1 = min(box_a[2], box_b[2])
    if x1 <= x0:
        return 0.0
    inter = x1 - x0
    min_w = max(1.0, min(box_a[2] - box_a[0], box_b[2] - box_b[0]))
    return inter / min_w


def _group_clean_text_by_page(
    text_items: List[ClassifiedTextItem],
) -> Dict[int, List[ClassifiedTextItem]]:
    by_page: Dict[int, List[ClassifiedTextItem]] = defaultdict(list)
    for item in text_items:
        if item.is_boilerplate or not item.text or not item.text.strip():
            continue
        by_page[item.page].append(item)
    for page_num in by_page:
        by_page[page_num].sort(
            key=lambda t: (
                t.bbox[1] if t.bbox and len(t.bbox) == 4 else 1e9,
                t.bbox[0] if t.bbox and len(t.bbox) == 4 else 1e9,
            )
        )
    return by_page


def _resolve_preceding_section_heading(
    page: int,
    target_y0: Optional[float],
    clean_by_page: Dict[int, List[ClassifiedTextItem]],
    all_clean_items: List[ClassifiedTextItem],
) -> Optional[str]:
    """Find the most recent non-empty section heading active at or before target_y0."""
    page_blocks = clean_by_page.get(page, [])
    if target_y0 is not None:
        preceding = [
            b
            for b in page_blocks
            if b.section_heading
            and (not b.bbox or len(b.bbox) != 4 or b.bbox[1] <= target_y0 + 10.0)
        ]
        if preceding:
            return preceding[-1].section_heading
    elif page_blocks:
        with_heading = [b for b in page_blocks if b.section_heading]
        if with_heading:
            return with_heading[0].section_heading

    # Fallback to latest non-empty section heading from earlier pages
    for item in reversed(all_clean_items):
        if item.page < page and item.section_heading:
            return item.section_heading
    return None


def _merge_multiline_caption(
    start_idx: int,
    page_blocks: List[ClassifiedTextItem],
    stop_y: Optional[float] = None,
) -> str:
    """Merge consecutive short caption continuation blocks (e.g. wrapped '(Example\\nScenario)')."""
    parts = [_norm_ws(page_blocks[start_idx].text)]
    prev_box = page_blocks[start_idx].bbox

    for j in range(start_idx + 1, len(page_blocks)):
        nxt = page_blocks[j]
        nxt_text = _norm_ws(nxt.text)
        if not nxt_text:
            break
        if _TABLE_CAPTION_RE.match(nxt_text) or _IMAGE_CAPTION_RE.match(nxt_text):
            break
        if _FOOTNOTE_LINE_RE.match(nxt_text):
            break
        if nxt.bbox and len(nxt.bbox) == 4 and prev_box and len(prev_box) == 4:
            if stop_y is not None and nxt.bbox[3] > stop_y + 4.0:
                break
            v_gap = nxt.bbox[1] - prev_box[3]
            if v_gap > 16.0:
                break
            # Only merge continuation fragments, not new full prose paragraphs
            if len(nxt_text) > 120:
                break
            # Stop if previous line already closed a sentence and next is not closing parens
            prev_joined = " ".join(parts)
            unbalanced_paren = prev_joined.count("(") > prev_joined.count(")")
            if not unbalanced_paren and len(nxt_text.split()) > 8:
                break
            parts.append(nxt_text)
            prev_box = nxt.bbox
        else:
            break

    return _norm_ws(" ".join(parts))


def enrich_tables_with_spatial_metadata(
    tables: List[ClassifiedTableItem],
    text_items: List[ClassifiedTextItem],
) -> List[ClassifiedTableItem]:
    """Attach spatially matched table numbers, multi-line captions, and section headings."""
    clean_items = [t for t in text_items if not t.is_boilerplate and t.text.strip()]
    clean_by_page = _group_clean_text_by_page(clean_items)

    enriched: List[ClassifiedTableItem] = []
    for table in tables:
        page_blocks = clean_by_page.get(table.page, [])
        t_box = table.bbox if table.bbox and len(table.bbox) == 4 else None

        matched_caption: Optional[str] = table.caption
        matched_number: Optional[str] = table.table_number
        matched_section: Optional[str] = table.section_heading
        caption_block_section: Optional[str] = None

        if t_box is not None and page_blocks:
            tx0, ty0, tx1, ty1 = t_box
            above_candidates: List[Tuple[float, int, re.Match[str]]] = []
            below_candidates: List[Tuple[float, int, re.Match[str]]] = []

            for idx, blk in enumerate(page_blocks):
                if not blk.bbox or len(blk.bbox) != 4:
                    continue
                bx0, by0, bx1, by1 = blk.bbox
                blk_text = _norm_ws(blk.text)
                m = _TABLE_CAPTION_RE.match(blk_text)
                if not m:
                    continue

                if by1 <= ty0 + 8.0:
                    dy = max(0.0, ty0 - by1)
                    if dy <= 75.0:
                        above_candidates.append((dy, idx, m))
                elif by0 >= ty1 - 6.0:
                    dy = max(0.0, by0 - ty1)
                    if dy <= 45.0:
                        below_candidates.append((dy, idx, m))

            if above_candidates:
                above_candidates.sort(key=lambda c: c[0])
                _, cap_idx, m = above_candidates[0]
                matched_number = _norm_ws(m.group(1))
                matched_caption = _merge_multiline_caption(cap_idx, page_blocks, stop_y=ty0)
                caption_block_section = page_blocks[cap_idx].section_heading
            elif below_candidates:
                below_candidates.sort(key=lambda c: c[0])
                _, cap_idx, m = below_candidates[0]
                matched_number = _norm_ws(m.group(1))
                matched_caption = _merge_multiline_caption(cap_idx, page_blocks, stop_y=None)
                caption_block_section = page_blocks[cap_idx].section_heading

        if not matched_section:
            matched_section = caption_block_section or _resolve_preceding_section_heading(
                page=table.page,
                target_y0=t_box[1] if t_box else None,
                clean_by_page=clean_by_page,
                all_clean_items=clean_items,
            )

        updated_meta = dict(table.metadata)
        if matched_number:
            updated_meta["table_number"] = matched_number
        if matched_caption:
            updated_meta["caption"] = matched_caption
        if matched_section:
            updated_meta["section_heading"] = matched_section

        enriched.append(
            table.model_copy(
                update={
                    "table_number": matched_number,
                    "caption": matched_caption,
                    "section_heading": matched_section,
                    "metadata": updated_meta,
                }
            )
        )

    return enriched


def _extract_meaningful_ocr(image_bytes: bytes, ocr_engine: str = "auto") -> Optional[str]:
    """Run existing OCR on an image and keep output only when coherent text exists."""
    text, _, err = ocr_image_bytes(image_bytes, preferred_engine=ocr_engine)
    if err or not text:
        return None
    cleaned = _norm_ws(text)
    alpha_num = re.sub(r"[^A-Za-z0-9]+", "", cleaned)
    if len(alpha_num) < 8:
        return None
    return cleaned


def enrich_images_with_spatial_metadata(
    images: List[ClassifiedImageItem],
    text_items: List[ClassifiedTextItem],
    extracted_root: Path,
    run_ocr_if_needed: bool = False,
    ocr_engine: str = "auto",
) -> List[ClassifiedImageItem]:
    """Associate non-decorative images with nearest captions/exhibits/sections via bbox."""
    clean_items = [t for t in text_items if not t.is_boilerplate and t.text.strip()]
    clean_by_page = _group_clean_text_by_page(clean_items)

    # Group non-decorative image boxes per page to detect intervening image rows
    content_boxes_by_page: Dict[int, List[Tuple[str, List[float]]]] = defaultdict(list)
    for img in images:
        if not img.is_decorative and img.bbox and len(img.bbox) == 4:
            content_boxes_by_page[img.page].append((img.image_id, img.bbox))

    enriched: List[ClassifiedImageItem] = []
    for img in images:
        if img.is_decorative:
            enriched.append(img)
            continue

        page_blocks = clean_by_page.get(img.page, [])
        i_box = img.bbox if img.bbox and len(img.bbox) == 4 else None

        matched_caption: Optional[str] = None
        matched_label: Optional[str] = None
        matched_section: Optional[str] = None
        nearby_parts: List[str] = []

        if i_box is not None and page_blocks:
            ix0, iy0, ix1, iy1 = i_box
            other_boxes = [
                box for oid, box in content_boxes_by_page.get(img.page, []) if oid != img.image_id
            ]

            candidates: List[Tuple[float, int, str, int, re.Match[str]]] = []
            for idx, blk in enumerate(page_blocks):
                if not blk.bbox or len(blk.bbox) != 4:
                    continue
                bx0, by0, bx1, by1 = blk.bbox
                blk_text = _norm_ws(blk.text)
                m = _IMAGE_CAPTION_RE.match(blk_text)
                if not m:
                    continue

                if by0 >= iy0 - 15.0 and by1 <= iy1 + 15.0:
                    # Caption sits inside or at the top edge of a composite figure bbox
                    direction = "inside"
                    dy = max(0.0, by0 - iy0) * 0.5
                    dir_rank = 0
                elif by1 <= iy0 + 18.0:
                    direction = "above"
                    dy = max(0.0, iy0 - by1)
                    if dy > 140.0:
                        continue
                    # Reject caption if another image row sits strictly between caption and this image
                    blocked = any(
                        obox[1] >= by1 - 4.0 and obox[3] <= iy0 + 4.0
                        for obox in other_boxes
                    )
                    if blocked:
                        continue
                    dir_rank = 0
                elif by0 >= iy1 - 12.0:
                    direction = "below"
                    dy = max(0.0, by0 - iy1)
                    if dy > 90.0:
                        continue
                    blocked = any(
                        obox[1] >= iy1 - 4.0 and obox[3] <= by0 + 4.0
                        for obox in other_boxes
                    )
                    # Reject a caption below img if it sits directly above or inside top of another figure below
                    belongs_to_next_figure = any(
                        (-22.0 <= (obox[1] - by1) <= 105.0 and by0 <= obox[1] + 25.0)
                        for obox in other_boxes
                    )
                    if blocked or belongs_to_next_figure:
                        continue
                    dir_rank = 1
                else:
                    continue

                h_overlap = _horizontal_overlap(i_box, blk.bbox)
                dir_penalty = 55.0 if dir_rank == 1 else 0.0
                score = dy + dir_penalty - (h_overlap * 6.0)
                candidates.append((score, dir_rank, direction, idx, m))

            if candidates:
                candidates.sort(key=lambda c: (c[0], c[1]))
                _, _, _, cap_idx, m = candidates[0]
                matched_label = _norm_ws(m.group(1))
                stop_y = iy0 if page_blocks[cap_idx].bbox and page_blocks[cap_idx].bbox[3] <= iy0 + 12.0 else None
                matched_caption = _merge_multiline_caption(cap_idx, page_blocks, stop_y=stop_y)
                matched_section = page_blocks[cap_idx].section_heading or matched_caption

            # Resolve section heading if no caption block provided one
            if not matched_section:
                matched_section = _resolve_preceding_section_heading(
                    page=img.page,
                    target_y0=iy0,
                    clean_by_page=clean_by_page,
                    all_clean_items=clean_items,
                )

            # Collect only tightly adjacent non-prose sub-caption/note lines (never below paragraphs or footers)
            for blk in page_blocks:
                if not blk.bbox or len(blk.bbox) != 4:
                    continue
                blk_text = _norm_ws(blk.text)
                if not blk_text or blk_text == matched_caption:
                    continue
                if _FOOTNOTE_LINE_RE.match(blk_text):
                    continue
                # Exclude running prose paragraphs below or above diagrams
                if len(blk_text) >= 120 or (blk_text.endswith(".") and len(blk_text.split()) >= 14):
                    continue
                cap_match = _IMAGE_CAPTION_RE.match(blk_text)
                if cap_match and matched_label and _norm_ws(cap_match.group(1)).lower() != matched_label.lower():
                    continue
                by0, by1 = blk.bbox[1], blk.bbox[3]
                # Only keep blocks inside the figure or within 40pt directly above/below without crossing another figure
                if by0 >= iy0 - 40.0 and by1 <= iy1 + 40.0:
                    belongs_elsewhere = any(
                        oid_box[1] != i_box and min(abs(by0 - oid_box[1][3]), abs(oid_box[1][1] - by1)) < min(abs(by0 - iy1), abs(iy0 - by1))
                        for oid_box in content_boxes_by_page.get(img.page, [])
                    )
                    if not belongs_elsewhere:
                        nearby_parts.append(blk_text)
        else:
            matched_section = _resolve_preceding_section_heading(
                page=img.page,
                target_y0=None,
                clean_by_page=clean_by_page,
                all_clean_items=clean_items,
            )

        ocr_text = img.ocr_text
        if run_ocr_if_needed and not ocr_text and (matched_caption is None or (img.is_composite_diagram and not img.component_labels)):
            img_file = extracted_root / img.image_path
            if img_file.is_file():
                try:
                    ocr_text = _extract_meaningful_ocr(img_file.read_bytes(), ocr_engine=ocr_engine)
                except Exception as exc:
                    logger.warning("Optional image OCR skipped for '%s': %s", img.image_id, exc)

        nearby_text = " ".join(nearby_parts).strip() or None
        updated_meta = dict(img.metadata)
        updated_meta.update(
            {
                "caption": matched_caption,
                "exhibit_label": matched_label,
                "section_heading": matched_section,
                "nearby_text": nearby_text,
                "component_labels": list(img.component_labels or []),
                "is_composite_diagram": bool(img.is_composite_diagram),
            }
        )

        enriched.append(
            img.model_copy(
                update={
                    "caption": matched_caption,
                    "exhibit_label": matched_label,
                    "section_heading": matched_section,
                    "nearby_text": nearby_text,
                    "ocr_text": ocr_text,
                    "metadata": updated_meta,
                }
            )
        )

    return enriched
