from typing import Dict, List, Optional

from app.schemas.rag import RagSourceReference
from app.schemas.search import SemanticSearchResult


def build_document_context(
    results: List[SemanticSearchResult],
    doc_names: Optional[Dict[str, str]] = None,
) -> str:
    """Format retrieved chunks into a clean, clearly separated context block for Gemini."""
    if not results:
        return ""

    blocks: List[str] = ["DOCUMENT CONTEXT"]
    for idx, item in enumerate(results, start=1):
        content_label = "Table" if item.content_type == "table" else "Text"
        header_lines = [
            f"SOURCE {idx}",
            f"Page: {item.page}",
            f"Content Type: {content_label}",
            f"Method: {item.chunking_method}",
            f"Chunk ID: {item.chunk_id}",
        ]
        if doc_names and item.document_id in doc_names:
            header_lines.insert(1, f"Source PDF: {doc_names[item.document_id]}")
        if item.section_heading:
            header_lines.append(f"Section: {item.section_heading}")

        body = item.text.strip()
        blocks.append("\n".join(header_lines) + "\n\n" + body)

    return "\n\n---\n\n".join(blocks)


def extract_source_references(
    results: List[SemanticSearchResult],
    doc_names: Optional[Dict[str, str]] = None,
) -> List[RagSourceReference]:
    """Preserve factual source metadata from semantic search results."""
    refs: List[RagSourceReference] = []
    for item in results:
        doc_name = doc_names.get(item.document_id) if doc_names else None
        refs.append(
            RagSourceReference(
                rank=item.rank,
                score=item.score,
                page=item.page,
                chunk_id=item.chunk_id,
                content_type=item.content_type,
                chunking_method=item.chunking_method,
                section_heading=item.section_heading,
                document_id=item.document_id if doc_names is not None else None,
                document_name=doc_name,
            )
        )
    return refs
