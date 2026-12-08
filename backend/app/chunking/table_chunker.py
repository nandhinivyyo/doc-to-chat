import logging
from typing import List, Tuple

from app.schemas.chunking import ChunkItem
from app.schemas.classification import ClassifiedTableItem

logger = logging.getLogger(__name__)


def format_table_chunk_text(table: ClassifiedTableItem) -> str:
    """Format a structured table into a simple, readable text representation."""
    page_label = table.page_range or f"Page {table.page}"
    lines: List[str] = [f"Table {table.table_id} ({page_label})"]
    if table.document_name:
        lines.append(f"Source PDF: {table.document_name}")
    if table.table_number:
        lines.append(f"Table Number: {table.table_number}")
    if table.caption:
        lines.append(f"Caption: {table.caption}")
    if table.section_heading:
        lines.append(f"Section: {table.section_heading}")
    if table.headers:
        lines.append("Headers: " + " | ".join(table.headers))
    for row_idx, row in enumerate(table.rows, start=1):
        lines.append(f"Row {row_idx}: " + " | ".join(row))
    return "\n".join(lines)


def create_table_chunks(
    tables: List[ClassifiedTableItem],
    document_id: str,
    document_name: str,
) -> Tuple[List[ChunkItem], List[str]]:
    """Create one intact table-aware chunk per validated Phase 3 table."""
    chunks: List[ChunkItem] = []
    warnings: List[str] = []

    for idx, table in enumerate(tables, start=1):
        if not table.headers and not table.rows:
            msg = f"Skipped empty table '{table.table_id}' on page {table.page}."
            logger.warning(msg)
            warnings.append(msg)
            continue

        page_range = table.page_range or (
            f"Pages {table.pages[0]}–{table.pages[-1]}"
            if len(table.pages) > 1
            else f"Page {table.page}"
        )
        content = format_table_chunk_text(table)
        chunks.append(
            ChunkItem(
                chunk_id=f"table_chunk_{idx:03d}",
                document_id=document_id,
                page=table.page,
                content_type="table",
                chunking_method="table_structured",
                content=content,
                metadata={
                    "document_id": document_id,
                    "document_name": document_name,
                    "table_id": table.table_id,
                    "table_number": table.table_number or table.metadata.get("table_number"),
                    "caption": table.caption or table.metadata.get("caption"),
                    "section_heading": table.section_heading or table.metadata.get("section_heading"),
                    "page_range": page_range,
                    "pages": table.pages or [table.page],
                    "headers": table.headers,
                    "rows": table.rows,
                    "structured_data": table.structured_data,
                    "markdown": table.markdown,
                    "bbox": table.bbox,
                    "extraction_method": table.extraction_method,
                    "row_count": len(table.rows),
                    "col_count": len(table.headers),
                },
            )
        )

    return chunks, warnings
