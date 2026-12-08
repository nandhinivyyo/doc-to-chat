import logging
import re
from typing import Any, List, Optional, Tuple

import pymupdf

from app.schemas.document import TableItem

logger = logging.getLogger(__name__)


_PUA_BULLET_RE = re.compile(r"[\uf0b7\uf0a7\uf076\uf0d8\uf0fc\uf0a8\uf0b0]")


def _normalize_cell_value(cell: Any) -> str:
    """Normalize multi-line cell text while preserving clear word boundaries and bullets."""
    if cell is None:
        return ""
    raw_str = _PUA_BULLET_RE.sub("• ", str(cell))
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in raw_str.splitlines()]
    joined = " ".join(ln for ln in lines if ln)
    return re.sub(r"\s+", " ", joined).strip()


def clean_table_rows(raw_rows: Optional[List[List[Any]]]) -> List[List[str]]:
    """Normalize cell values, drop blank rows/columns, and unwrap merged single-cell banners."""
    if not raw_rows:
        return []

    cleaned_rows: List[List[str]] = []
    for row in raw_rows:
        if not row:
            continue
        cleaned_cells = [_normalize_cell_value(cell) for cell in row]
        if any(cell != "" for cell in cleaned_cells):
            cleaned_rows.append(cleaned_cells)

    if not cleaned_rows:
        return []

    max_cols = max(len(r) for r in cleaned_rows)
    normalized = [r + [""] * (max_cols - len(r)) for r in cleaned_rows]

    # Remove columns that are completely empty across all rows
    non_empty_col_indices = [
        col_idx
        for col_idx in range(max_cols)
        if any(row[col_idx] != "" for row in normalized)
    ]
    if not non_empty_col_indices:
        return []

    aligned = [[row[idx] for idx in non_empty_col_indices] for row in normalized]

    # If row 0 is a single merged banner cell above a multi-column header row, promote row 1 as header
    while (
        len(aligned) >= 3
        and sum(1 for c in aligned[0] if c) == 1
        and sum(1 for c in aligned[1] if c) >= 2
    ):
        aligned.pop(0)

    return aligned


def is_valid_table(rows: List[List[str]]) -> bool:
    """Filter out single-cell or decorative layout boxes that are not real tables."""
    if len(rows) < 2:
        return False
    col_count = len(rows[0]) if rows else 0
    if col_count < 2:
        return False
    non_empty_cells = sum(1 for row in rows for cell in row if cell)
    return non_empty_cells >= 3


def table_to_markdown(rows: List[List[str]]) -> str:
    """Convert structured 2D table rows into a Markdown table representation."""
    if not rows:
        return ""
    headers = [cell.replace("|", "\\|") for cell in rows[0]]
    col_count = len(headers)
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * col_count) + " |",
    ]
    for row in rows[1:]:
        escaped = [cell.replace("|", "\\|") for cell in row]
        lines.append("| " + " | ".join(escaped) + " |")
    return "\n".join(lines)


def _build_table_item(
    rows: List[List[str]],
    document_name: str,
    page_number: int,
    index: int,
    extractor: str,
    bbox: Optional[List[float]] = None,
) -> TableItem:
    return TableItem(
        content_id=f"table_{index:04d}",
        document=document_name,
        page=page_number,
        row_count=len(rows),
        col_count=len(rows[0]) if rows else 0,
        headers=rows[0] if rows else [],
        data=rows,
        markdown=table_to_markdown(rows),
        extractor=extractor,  # type: ignore[arg-type]
        bbox=bbox,
    )


def extract_page_tables(
    pymupdf_page: pymupdf.Page,
    plumber_page: Optional[Any],
    document_name: str,
    page_number: int,
    start_index: int = 1,
) -> Tuple[List[TableItem], List[str]]:
    """Extract tables from a page using PyMuPDF first and pdfplumber (with bboxes) as fallback."""
    tables: List[TableItem] = []
    errors: List[str] = []
    next_idx = start_index
    pymupdf_failed = False

    # 1. Primary extractor: PyMuPDF find_tables()
    try:
        found = pymupdf_page.find_tables()
        for tbl in getattr(found, "tables", []):
            raw_rows = tbl.extract()
            cleaned = clean_table_rows(raw_rows)
            if not is_valid_table(cleaned):
                continue
            bbox = [round(float(v), 2) for v in tbl.bbox] if getattr(tbl, "bbox", None) else None
            tables.append(
                _build_table_item(
                    rows=cleaned,
                    document_name=document_name,
                    page_number=page_number,
                    index=next_idx,
                    extractor="pymupdf",
                    bbox=bbox,
                )
            )
            next_idx += 1
    except Exception as exc:
        pymupdf_failed = True
        msg = f"PyMuPDF table extraction failed on '{document_name}' page {page_number}: {exc}"
        logger.warning(msg)
        errors.append(msg)

    # 2. Fallback extractor: pdfplumber find_tables() (preserves bbox for captions/footnotes)
    if (not tables or pymupdf_failed) and plumber_page is not None:
        try:
            plumber_found = plumber_page.find_tables() or []
            for p_tbl in plumber_found:
                raw_rows = p_tbl.extract()
                cleaned = clean_table_rows(raw_rows)
                if not is_valid_table(cleaned):
                    continue
                bbox = (
                    [round(float(v), 2) for v in p_tbl.bbox]
                    if getattr(p_tbl, "bbox", None)
                    else None
                )
                tables.append(
                    _build_table_item(
                        rows=cleaned,
                        document_name=document_name,
                        page_number=page_number,
                        index=next_idx,
                        extractor="pdfplumber",
                        bbox=bbox,
                    )
                )
                next_idx += 1
            if tables:
                logger.info(
                    "pdfplumber fallback extracted %d table(s) on '%s' page %d",
                    len(tables),
                    document_name,
                    page_number,
                )
        except Exception as exc:
            msg = f"pdfplumber fallback failed on '{document_name}' page {page_number}: {exc}"
            logger.error(msg)
            errors.append(msg)

    return tables, errors
