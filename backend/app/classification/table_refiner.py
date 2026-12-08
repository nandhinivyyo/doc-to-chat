import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pdfplumber

from app.extraction.table_extractor import clean_table_rows, is_valid_table, table_to_markdown
from app.schemas.classification import ClassifiedTableItem
from app.schemas.document import TableItem

logger = logging.getLogger(__name__)


_PUA_BULLET_RE = re.compile(r"[\uf0b7\uf0a7\uf076\uf0d8\uf0fc\uf0a8\uf0b0]")


def _normalize_cell_text(cell: str) -> str:
    """Normalize internal whitespace and Private-Use bullet glyphs without altering values."""
    replaced = _PUA_BULLET_RE.sub("• ", cell or "")
    return re.sub(r"\s+", " ", replaced).strip()


def score_table_quality(rows: List[List[str]]) -> Tuple[float, Dict[str, int]]:
    """Compute a generic quality score for extracted table rows.

    Rewards clean word separation and well-formed numeric tokens; penalizes
    concatenated words (missing spaces) and split numeric punctuation.
    """
    if not rows:
        return 0.0, {"merged_tokens": 0, "split_punct": 0, "word_tokens": 0}

    merged_tokens = 0
    split_punct = 0
    word_tokens = 0
    non_empty_cells = 0

    for row in rows:
        for cell in row:
            if not cell:
                continue
            non_empty_cells += 1
            tokens = cell.split()
            word_tokens += len(tokens)

            for tok in tokens:
                if re.search(r"[a-z]{2,}[A-Z][a-z]+", tok):
                    merged_tokens += 1
                alpha_only = re.sub(r"[^A-Za-z]", "", tok)
                if len(alpha_only) >= 18:
                    merged_tokens += 1

            if re.search(r"\d\s+[,.-](?:\s|$)|-\s+,", cell):
                split_punct += 1

    score = (
        non_empty_cells * 1.0
        + word_tokens * 0.4
        - merged_tokens * 3.0
        - split_punct * 2.5
    )
    return round(score, 2), {
        "merged_tokens": merged_tokens,
        "split_punct": split_punct,
        "word_tokens": word_tokens,
    }


def _extract_plumber_candidates_by_page(
    pdf_path: Optional[Path],
    target_pages: set[int],
) -> Dict[int, List[Tuple[List[List[str]], Optional[List[float]]]]]:
    """Extract pdfplumber tables and bounding boxes for pages that contain raw tables."""
    if not pdf_path or not pdf_path.is_file() or not target_pages:
        return {}

    results: Dict[int, List[Tuple[List[List[str]], Optional[List[float]]]]] = {}
    try:
        with pdfplumber.open(str(pdf_path)) as plumber_doc:
            for page_num in sorted(target_pages):
                page_idx = page_num - 1
                if page_idx < 0 or page_idx >= len(plumber_doc.pages):
                    continue
                plumber_page = plumber_doc.pages[page_idx]
                page_candidates: List[Tuple[List[List[str]], Optional[List[float]]]] = []
                for found_tbl in plumber_page.find_tables() or []:
                    raw_rows = found_tbl.extract()
                    cleaned = clean_table_rows(raw_rows)
                    if not is_valid_table(cleaned):
                        continue
                    bbox = (
                        [round(float(v), 2) for v in found_tbl.bbox]
                        if getattr(found_tbl, "bbox", None)
                        else None
                    )
                    page_candidates.append((cleaned, bbox))
                if page_candidates:
                    results[page_num] = page_candidates
    except Exception as exc:
        logger.warning("pdfplumber table comparison failed for '%s': %s", pdf_path.name, exc)

    return results


def _bbox_iou(box_a: Optional[List[float]], box_b: Optional[List[float]]) -> float:
    if not box_a or not box_b or len(box_a) != 4 or len(box_b) != 4:
        return 0.0
    x0 = max(box_a[0], box_b[0])
    y0 = max(box_a[1], box_b[1])
    x1 = min(box_a[2], box_b[2])
    y1 = min(box_a[3], box_b[3])
    if x1 <= x0 or y1 <= y0:
        return 0.0
    inter = (x1 - x0) * (y1 - y0)
    area_a = max(0.0, box_a[2] - box_a[0]) * max(0.0, box_a[3] - box_a[1])
    area_b = max(0.0, box_b[2] - box_b[0]) * max(0.0, box_b[3] - box_b[1])
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def _match_plumber_table(
    raw_table: TableItem,
    candidates: List[Tuple[List[List[str]], Optional[List[float]]]],
) -> Optional[Tuple[List[List[str]], Optional[List[float]]]]:
    """Find the matching pdfplumber table by bounding-box overlap or shape similarity."""
    if not candidates:
        return None

    best_candidate = None
    best_iou = 0.0
    for rows, bbox in candidates:
        iou = _bbox_iou(raw_table.bbox, bbox)
        if iou > best_iou:
            best_iou = iou
            best_candidate = (rows, bbox)

    if best_candidate is not None and best_iou >= 0.4:
        return best_candidate

    for rows, bbox in candidates:
        if len(rows) == raw_table.row_count and len(rows[0]) == raw_table.col_count:
            return (rows, bbox)

    return None


def _build_structured_rows(headers: List[str], data_rows: List[List[str]]) -> List[Dict[str, str]]:
    """Convert headers and data rows into list of key-value dicts with unique column keys."""
    seen: Dict[str, int] = {}
    unique_headers: List[str] = []
    for idx, hdr in enumerate(headers):
        base = hdr.strip() or f"column_{idx + 1}"
        count = seen.get(base, 0) + 1
        seen[base] = count
        unique_headers.append(base if count == 1 else f"{base}_{count}")

    structured: List[Dict[str, str]] = []
    for row in data_rows:
        record = {
            unique_headers[i]: (row[i] if i < len(row) else "")
            for i in range(len(unique_headers))
        }
        structured.append(record)
    return structured


def _reextract_plumber_bounded(
    plumber_doc: Optional[Any],
    page_num: int,
    raw_bbox: Optional[List[float]],
) -> Optional[List[List[str]]]:
    """Retry pdfplumber with explicit horizontal borders from raw_bbox for open page-break tables."""
    if not plumber_doc or not raw_bbox or len(raw_bbox) != 4:
        return None
    page_idx = page_num - 1
    if page_idx < 0 or page_idx >= len(plumber_doc.pages):
        return None
    plumber_page = plumber_doc.pages[page_idx]
    try:
        tables = plumber_page.extract_tables(
            table_settings={
                "explicit_horizontal_lines": [float(raw_bbox[1]), float(raw_bbox[3])],
            }
        )
        best: Optional[List[List[str]]] = None
        for raw_rows in tables or []:
            cleaned = clean_table_rows(raw_rows)
            if not is_valid_table(cleaned):
                continue
            if best is None or len(cleaned) > len(best):
                best = cleaned
        return best
    except Exception:
        return None


def refine_tables(
    raw_tables: List[TableItem],
    document_id: str,
    document_name: str,
    pdf_path: Optional[Path] = None,
) -> Tuple[List[ClassifiedTableItem], int]:
    """Compare raw tables against pdfplumber and return cleaned ClassifiedTableItems."""
    target_pages = {tbl.page for tbl in raw_tables}
    plumber_by_page = _extract_plumber_candidates_by_page(pdf_path, target_pages)
    plumber_doc = None
    if pdf_path and pdf_path.is_file() and target_pages:
        try:
            plumber_doc = pdfplumber.open(str(pdf_path))
        except Exception:
            plumber_doc = None

    classified: List[ClassifiedTableItem] = []
    refined_count = 0

    try:
        for raw in raw_tables:
            raw_rows_norm = [[_normalize_cell_text(c) for c in row] for row in raw.data]
            raw_score, raw_metrics = score_table_quality(raw_rows_norm)

            chosen_rows = raw_rows_norm
            chosen_extractor = raw.extractor
            chosen_bbox = raw.bbox
            comparison_note = "kept_raw_extraction"

            matched = _match_plumber_table(raw, plumber_by_page.get(raw.page, []))
            if matched is not None:
                plumber_rows_raw, plumber_bbox = matched
                plumber_rows = [[_normalize_cell_text(c) for c in row] for row in plumber_rows_raw]

                # If pdfplumber dropped trailing open-border rows, retry bounded by PyMuPDF's bbox
                if len(plumber_rows) < len(raw_rows_norm) and raw.bbox:
                    bounded_rows = _reextract_plumber_bounded(plumber_doc, raw.page, raw.bbox)
                    if bounded_rows and len(bounded_rows) >= len(raw_rows_norm):
                        plumber_rows = [[_normalize_cell_text(c) for c in row] for row in bounded_rows]

                plumber_score, _ = score_table_quality(plumber_rows)
                same_cols = (
                    bool(plumber_rows)
                    and bool(raw_rows_norm)
                    and len(plumber_rows[0]) == len(raw_rows_norm[0])
                )

                # Guard: never replace a fuller table with a truncated pdfplumber extraction
                if (
                    same_cols
                    and len(plumber_rows) >= len(raw_rows_norm)
                    and plumber_score > raw_score
                ):
                    chosen_rows = plumber_rows
                    chosen_extractor = "pdfplumber"
                    chosen_bbox = raw.bbox or plumber_bbox
                    refined_count += 1
                    comparison_note = (
                        f"selected_pdfplumber_over_{raw.extractor}"
                        f"(plumber_score={plumber_score}, raw_score={raw_score})"
                    )
                    logger.info(
                        "Table '%s' on '%s' page %d refined using pdfplumber (%s)",
                        raw.content_id,
                        document_name,
                        raw.page,
                        comparison_note,
                    )
                else:
                    comparison_note = (
                        f"kept_{raw.extractor}"
                        f"(raw_score={raw_score}, plumber_score={plumber_score})"
                    )

            headers = chosen_rows[0] if chosen_rows else []
            data_rows = chosen_rows[1:] if len(chosen_rows) > 1 else []
            structured_data = _build_structured_rows(headers, data_rows)
            markdown = table_to_markdown(chosen_rows)

            classified.append(
                ClassifiedTableItem(
                    table_id=raw.content_id,
                    content_id=raw.content_id,
                    document_id=document_id,
                    document_name=document_name,
                    page=raw.page,
                    headers=headers,
                    rows=data_rows,
                    structured_data=structured_data,
                    markdown=markdown,
                    bbox=chosen_bbox,
                    extraction_method=chosen_extractor,
                    pages=[raw.page],
                    page_range=f"Page {raw.page}",
                    metadata={
                        "row_count": len(chosen_rows),
                        "data_row_count": len(data_rows),
                        "col_count": len(headers),
                        "quality_score": score_table_quality(chosen_rows)[0],
                        "raw_quality_metrics": raw_metrics,
                        "comparison": comparison_note,
                    },
                )
            )
    finally:
        if plumber_doc is not None:
            try:
                plumber_doc.close()
            except Exception:
                pass

    return classified, refined_count


def _norm_header_row(headers: List[str]) -> List[str]:
    return [re.sub(r"\s+", " ", h or "").strip().lower() for h in headers]


def _classify_cell_kind(cell: str) -> str:
    """Classify a single table cell by structural data kind for continuation matching."""
    text = _normalize_cell_text(cell)
    if not text or text in {"—", "-", "--", "N/A", "n/a", "NA"}:
        return "empty"
    if re.search(r"[$€£¥]|\b(?:usd|eur|gbp|inr)\b", text, re.IGNORECASE):
        return "currency"
    if re.fullmatch(r"[-+]?[\d,]+(?:\.\d+)?\s*%", text):
        return "percent"
    if re.fullmatch(r"[-+]?[\d,]+(?:\.\d+)?(?:\s*(?:[-–to]+)\s*[-+]?[\d,]+(?:\.\d+)?)?(?:\s*[A-Za-z/%°²³]+){0,2}", text):
        return "number"
    return "text"


def _column_signatures(rows: List[List[str]], col_count: int) -> List[str]:
    """Infer dominant cell type per column across the given rows."""
    sigs: List[str] = []
    for col_idx in range(col_count):
        counts: Dict[str, int] = {}
        for row in rows:
            val = row[col_idx] if col_idx < len(row) else ""
            kind = _classify_cell_kind(val)
            if kind == "empty":
                continue
            counts[kind] = counts.get(kind, 0) + 1
        if not counts:
            sigs.append("empty")
        else:
            top_kind, top_count = max(counts.items(), key=lambda kv: kv[1])
            total_non_empty = sum(counts.values())
            sigs.append(top_kind if (top_count / total_non_empty) >= 0.55 else "mixed")
    return sigs


def _signatures_compatible(prev_sig: List[str], curr_sig: List[str]) -> bool:
    """Verify two same-width column type signatures agree closely enough to be one table."""
    if len(prev_sig) != len(curr_sig) or not prev_sig:
        return False
    numeric_kinds = {"currency", "percent", "number"}
    mismatches = 0
    for a, b in zip(prev_sig, curr_sig):
        if a == b or "empty" in {a, b} or "mixed" in {a, b}:
            continue
        if a in numeric_kinds and b in numeric_kinds:
            continue
        mismatches += 1
    return mismatches <= max(0, len(prev_sig) // 4)


def _bboxes_x_aligned(
    box_a: Optional[List[float]],
    box_b: Optional[List[float]],
) -> bool:
    """Check whether two table bounding boxes align horizontally across pages."""
    if not box_a or not box_b or len(box_a) != 4 or len(box_b) != 4:
        return True
    width_a = max(1.0, float(box_a[2]) - float(box_a[0]))
    width_b = max(1.0, float(box_b[2]) - float(box_b[0]))
    width_ratio = min(width_a, width_b) / max(width_a, width_b)
    left_delta = abs(float(box_a[0]) - float(box_b[0]))
    return left_delta <= 40.0 and width_ratio >= 0.70


def _sections_conflict(sec_a: Optional[str], sec_b: Optional[str]) -> bool:
    """Return True when both tables carry clearly unrelated named section headings."""
    norm_a = re.sub(r"[^a-z0-9\s]", " ", (sec_a or "").lower()).strip()
    norm_b = re.sub(r"[^a-z0-9\s]", " ", (sec_b or "").lower()).strip()
    if not norm_a or not norm_b or norm_a == norm_b:
        return False
    generic = {"general", "introduction", "overview", "appendix", "document"}
    if norm_a in generic or norm_b in generic:
        return False
    toks_a = {t for t in norm_a.split() if len(t) > 2}
    toks_b = {t for t in norm_b.split() if len(t) > 2}
    if not toks_a or not toks_b:
        return False
    return len(toks_a & toks_b) == 0


def _looks_like_data_continuation_row(
    prev: ClassifiedTableItem,
    curr_first_row: List[str],
    curr_body_rows: List[List[str]],
) -> bool:
    """Heuristic: check whether curr.headers actually holds data rows rather than new headers."""
    if not curr_first_row:
        return False
    # If any cell in curr's top row is purely numeric/currency/percent while prev header wasn't, it's data
    prev_hdr_kinds = [_classify_cell_kind(h) for h in prev.headers]
    curr_top_kinds = [_classify_cell_kind(c) for c in curr_first_row]
    numeric_kinds = {"currency", "percent", "number"}
    for pk, ck in zip(prev_hdr_kinds, curr_top_kinds):
        if pk == "text" and ck in numeric_kinds:
            return True
    # Also check if curr_first_row matches the type pattern of prev.rows more closely than prev.headers
    if prev.rows and curr_body_rows:
        prev_body_sig = _column_signatures(prev.rows, len(prev.headers))
        curr_all_sig = _column_signatures([curr_first_row] + curr_body_rows, len(prev.headers))
        return _signatures_compatible(prev_body_sig, curr_all_sig)
    return True


def merge_multipage_tables(tables: List[ClassifiedTableItem]) -> List[ClassifiedTableItem]:
    """Group consecutive multi-page table parts (including across intervening prose) into one table."""
    if len(tables) < 2:
        return tables

    merged: List[ClassifiedTableItem] = []
    for curr in tables:
        if not merged:
            merged.append(curr)
            continue

        prev = merged[-1]
        prev_last_page = max(prev.pages) if prev.pages else prev.page
        same_col_count = bool(prev.headers) and len(prev.headers) == len(curr.headers)

        if curr.page == prev_last_page + 1 and same_col_count:
            prev_num = (prev.table_number or "").strip().lower()
            curr_num = (curr.table_number or "").strip().lower()
            prev_cap = _normalize_cell_text(prev.caption or "").lower()
            curr_cap = _normalize_cell_text(curr.caption or "").lower()

            has_cont_marker = (
                "continued" in curr_cap
                or "(cont" in curr_cap
                or "continued" in curr_num
                or "continued" in " ".join(curr.headers).lower()
            )
            same_explicit_num = bool(prev_num and curr_num and prev_num == curr_num)
            different_explicit_num = bool(prev_num and curr_num and prev_num != curr_num and not has_cont_marker)
            distinct_new_caption = bool(
                curr_cap
                and not has_cont_marker
                and not same_explicit_num
                and (not prev_cap or prev_cap != curr_cap)
            )

            same_repeated_headers = (
                not different_explicit_num
                and not distinct_new_caption
                and _norm_header_row(curr.headers) == _norm_header_row(prev.headers)
            )

            # Structural continuation supports mid-page breaks (explanatory paragraph between parts)
            prev_data_rows = prev.rows if prev.rows else [prev.headers]
            prev_sig = _column_signatures(prev_data_rows, len(prev.headers))
            curr_all_rows = [curr.headers] + curr.rows
            curr_sig = _column_signatures(curr_all_rows, len(curr.headers))

            structural_continuation = (
                not curr_num
                and not distinct_new_caption
                and not _sections_conflict(prev.section_heading, curr.section_heading)
                and _bboxes_x_aligned(prev.bbox, curr.bbox)
                and _signatures_compatible(prev_sig, curr_sig)
                and _looks_like_data_continuation_row(prev, curr.headers, curr.rows)
            )

            should_merge = not different_explicit_num and not distinct_new_caption and (
                same_explicit_num or has_cont_marker or same_repeated_headers or structural_continuation
            )

            if should_merge:
                appended_rows = list(curr.rows)
                if not same_repeated_headers and _norm_header_row(curr.headers) != _norm_header_row(prev.headers):
                    appended_rows = [list(curr.headers)] + appended_rows

                combined_rows = list(prev.rows) + appended_rows
                combined_pages = sorted(set((prev.pages or [prev.page]) + (curr.pages or [curr.page])))
                page_range = (
                    f"Pages {combined_pages[0]}–{combined_pages[-1]}"
                    if len(combined_pages) > 1
                    else f"Page {combined_pages[0]}"
                )
                combined_matrix = [list(prev.headers)] + combined_rows
                updated_meta = dict(prev.metadata)
                updated_meta.update(
                    {
                        "row_count": len(combined_matrix),
                        "data_row_count": len(combined_rows),
                        "col_count": len(prev.headers),
                        "pages": combined_pages,
                        "page_range": page_range,
                        "merged_from_tables": list(
                            dict.fromkeys(
                                list(updated_meta.get("merged_from_tables") or [prev.table_id])
                                + [curr.table_id]
                            )
                        ),
                    }
                )
                merged[-1] = prev.model_copy(
                    update={
                        "rows": combined_rows,
                        "structured_data": _build_structured_rows(prev.headers, combined_rows),
                        "markdown": table_to_markdown(combined_matrix),
                        "pages": combined_pages,
                        "page_range": page_range,
                        "metadata": updated_meta,
                    }
                )
                logger.info(
                    "Merged multi-page continuation table '%s' (page %d) into '%s' (%s)",
                    curr.table_id,
                    curr.page,
                    prev.table_id,
                    page_range,
                )
                continue

        merged.append(curr)

    return merged


