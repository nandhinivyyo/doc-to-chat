import logging
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from app.classification.classifier import classify_document
from app.classification.spatial_enricher import enrich_tables_with_spatial_metadata
from app.classification.storage import load_classified_document
from app.core.config import Settings
from app.embeddings.pipeline import get_document_vector_dir
from app.schemas.classification import (
    ClassifiedDocumentResponse,
    ClassifiedTableItem,
    ClassifiedTextItem,
)
from app.schemas.rag import RagSourceReference, RagTableAttachment
from app.schemas.search import SemanticSearchResult
from app.services.semantic_search import embed_query, search_single_index
from app.vectorstore.faiss_store import load_faiss_index_and_metadata

logger = logging.getLogger(__name__)

_TABLE_NUMBER_RE = re.compile(
    r"\b(table\s+(?=[A-Za-z0-9.\-]*\d)[A-Za-z0-9]+(?:[.\-][A-Za-z0-9]+)*)\b",
    re.IGNORECASE,
)

_TABLE_REQUEST_PATTERNS = (
    _TABLE_NUMBER_RE,
    re.compile(
        r"\b(?:show|give|display|retrieve|get|find|return|print|extract|provide|see)\b.*\btable\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\btable\s+(?:about|for|of|on|under|below|above|in|with|showing|listing|summarizing)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:cost|costs|savings|configuration|configurations|summary|comparison|data|values)\s+(?:in\s+the\s+)?table\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bvalues\s+in\s+the\b.*\btable\b", re.IGNORECASE),
)

_STOPWORDS = {
    "a", "an", "the", "of", "for", "in", "on", "to", "with", "under", "below",
    "above", "and", "or", "is", "are", "me", "show", "give", "display",
    "retrieve", "get", "find", "return", "see", "provide", "table", "section",
    "about", "what", "values", "data", "please",
}

_FOOTNOTE_START_RE = re.compile(
    r"^(?:[A-Z]\s+[A-Za-z0-9]|[A-Z]{2,}[a-z]|[A-Z][a-z]+\s+of\b|\*|†|Note:|Notes:|Source:)"
)


@dataclass
class TableRetrievalResult:
    """Structured result returned by table_retriever for a chat query."""

    is_table_query: bool
    missing_explicit_number: Optional[str]
    tables: List[RagTableAttachment]
    sources: List[RagSourceReference]
    context_text: str


def extract_requested_table_number(query: str) -> Optional[str]:
    """Extract an explicit table identifier such as 'Table 9.2' from a query."""
    match = _TABLE_NUMBER_RE.search(query or "")
    if not match:
        return None
    return re.sub(r"\s+", " ", match.group(1)).strip()


def is_table_request_query(query: str) -> bool:
    """Detect whether a user query explicitly asks to retrieve or view a table."""
    cleaned = (query or "").strip()
    if not cleaned:
        return False
    return any(pattern.search(cleaned) for pattern in _TABLE_REQUEST_PATTERNS)


def _stem_token(word: str) -> str:
    if len(word) > 4 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _tokenize(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    return {_stem_token(w) for w in words if len(w) > 1 and w not in _STOPWORDS}


def _norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def extract_table_footnotes(
    table: ClassifiedTableItem,
    text_items: List[ClassifiedTextItem],
) -> List[str]:
    """Extract lettered or marker-prefixed footnote lines positioned directly below table.bbox."""
    t_box = table.bbox
    if not t_box or len(t_box) != 4:
        return []

    table_bottom = t_box[3]
    last_page = max(table.pages) if table.pages else table.page
    candidates: List[Tuple[float, ClassifiedTextItem]] = []
    for item in text_items:
        if item.page != last_page or item.is_boilerplate or not item.bbox or len(item.bbox) != 4:
            continue
        by0 = item.bbox[1]
        if by0 >= table_bottom - 8.0 and (by0 - table_bottom) <= 30.0:
            candidates.append((by0, item))

    if not candidates:
        return []

    candidates.sort(key=lambda pair: pair[0])
    footnotes: List[str] = []
    for _, blk in candidates:
        raw_lines = [line.strip() for line in blk.text.splitlines() if line.strip()]
        if not raw_lines:
            continue
        if not _FOOTNOTE_START_RE.match(raw_lines[0]):
            continue

        # Merge wrapped continuation lines belonging to each footnote marker
        current_note: Optional[str] = None
        for line in raw_lines:
            if line.lower().startswith("for more information, see"):
                if current_note:
                    footnotes.append(current_note)
                    current_note = None
                break
            # Detect new marker line (e.g. "A Expected...", "B Assumed...", "DHalf...")
            if re.match(r"^(?:[A-Z]\s+\S|[A-Z][A-Z][a-z]+|\*|†|Note:|Notes:|Source:)", line):
                if current_note:
                    footnotes.append(current_note)
                current_note = _norm_ws(line)
            elif current_note is not None:
                current_note = _norm_ws(f"{current_note} {line}")
        if current_note:
            footnotes.append(current_note)

    return footnotes


def _to_table_attachment(
    table: ClassifiedTableItem,
    text_items: List[ClassifiedTextItem],
) -> RagTableAttachment:
    table_number = table.table_number or table.metadata.get("table_number")
    caption = table.caption or table.metadata.get("caption")
    section_heading = table.section_heading or table.metadata.get("section_heading")
    footnotes = extract_table_footnotes(table, text_items)

    page_range = table.page_range or (
        f"Pages {table.pages[0]}–{table.pages[-1]}"
        if len(table.pages) > 1
        else f"Page {table.page}"
    )

    return RagTableAttachment(
        table_id=table.table_id,
        table_number=str(table_number) if table_number else None,
        caption=str(caption) if caption else None,
        page_number=table.page,
        page_range=page_range,
        section_heading=str(section_heading) if section_heading else None,
        document_id=table.document_id,
        document_name=table.document_name,
        headers=list(table.headers),
        rows=[list(r) for r in table.rows],
        footnotes=footnotes,
        markdown=table.markdown or None,
    )


def _format_table_context(tables: List[RagTableAttachment]) -> str:
    """Format retrieved structured tables for concise Gemini grounding without reconstruction."""
    if not tables:
        return ""
    blocks: List[str] = ["DOCUMENT CONTEXT"]
    for idx, tbl in enumerate(tables, start=1):
        lines = [
            f"SOURCE {idx}",
            f"Page: {tbl.page_range or tbl.page_number}",
            "Content Type: Table",
            f"Table ID: {tbl.table_id}",
        ]
        if tbl.document_name:
            lines.append(f"Source PDF: {tbl.document_name}")
        if tbl.table_number:
            lines.append(f"Table Number: {tbl.table_number}")
        if tbl.caption:
            lines.append(f"Caption: {tbl.caption}")
        if tbl.section_heading:
            lines.append(f"Section: {tbl.section_heading}")
        if tbl.markdown:
            lines.append("")
            lines.append(tbl.markdown)
        if tbl.footnotes:
            lines.append("")
            lines.append("Footnotes:")
            lines.extend(tbl.footnotes)
        blocks.append("\n".join(lines))
    return "\n\n---\n\n".join(blocks)


def _load_enriched_classified(document_id: str, settings: Settings) -> ClassifiedDocumentResponse:
    extracted_root = settings.extracted_storage_path
    try:
        classified = load_classified_document(extracted_root, document_id)
    except FileNotFoundError:
        classified = classify_document(document_id=document_id, settings=settings)

    needs_table_enrichment = any(
        t.table_number is None and t.caption is None and t.section_heading is None
        for t in classified.tables
    )
    if needs_table_enrichment and classified.tables:
        enriched_tables = enrich_tables_with_spatial_metadata(classified.tables, classified.text)
        classified = classified.model_copy(update={"tables": enriched_tables})
    return classified


def retrieve_tables_for_query(
    document_id: str,
    query: str,
    settings: Settings,
    max_tables: int = 2,
) -> TableRetrievalResult:
    """Retrieve structured document tables using priority:
    1. Exact table number match
    2. Exact or strong caption match
    3. Section heading & contextual matching
    4. Existing table FAISS semantic search fallback
    """
    if not is_table_request_query(query):
        return TableRetrievalResult(
            is_table_query=False,
            missing_explicit_number=None,
            tables=[],
            sources=[],
            context_text="",
        )

    classified = _load_enriched_classified(document_id, settings)
    all_tables = classified.tables
    requested_num = extract_requested_table_number(query)

    if not all_tables:
        return TableRetrievalResult(
            is_table_query=True,
            missing_explicit_number=requested_num,
            tables=[],
            sources=[],
            context_text="",
        )

    matched_pairs: List[Tuple[float, ClassifiedTableItem]] = []

    # Priority 1: Exact table number match (e.g., "Table 9.2")
    if requested_num:
        req_norm = requested_num.lower()
        exact_matches = [
            (1.0, tbl)
            for tbl in all_tables
            if (tbl.table_number or "").strip().lower() == req_norm
            or f"{tbl.table_number or ''}:".lower().startswith(f"{req_norm}:")
            or (tbl.caption or "").strip().lower().startswith(req_norm)
        ]
        if exact_matches:
            matched_pairs = exact_matches
        else:
            # Explicit nonexistent table number -> do NOT substitute a different table
            return TableRetrievalResult(
                is_table_query=True,
                missing_explicit_number=requested_num,
                tables=[],
                sources=[],
                context_text="",
            )

    query_tokens = _tokenize(query)
    norm_query = _norm_ws(query).lower()

    # Priority 2: Exact or strong caption match
    if not matched_pairs and query_tokens:
        caption_scored: List[Tuple[float, ClassifiedTableItem]] = []
        for tbl in all_tables:
            cap_text = _norm_ws(tbl.caption or "").lower()
            if not cap_text:
                continue
            cap_tokens = _tokenize(cap_text)
            if not cap_tokens:
                continue
            overlap = len(query_tokens & cap_tokens) / max(1, len(query_tokens))
            # Check direct phrase overlap (e.g. "project costs and savings for casinghead vent gas recovery")
            stripped_q = re.sub(
                r"^(?:show|give|display|retrieve|get|find|return|what\s+is)\s+(?:me\s+)?(?:the\s+)?(?:table\s+(?:for|about|of)\s+)?",
                "",
                norm_query,
            ).strip(" ?.!")
            substring_hit = len(stripped_q) >= 12 and stripped_q in cap_text
            if substring_hit or overlap >= 0.5:
                score = 0.98 if substring_hit else min(0.95, 0.70 + overlap * 0.25)
                caption_scored.append((score, tbl))

        if caption_scored:
            caption_scored.sort(key=lambda pair: -pair[0])
            matched_pairs = caption_scored[:max_tables]

    # Priority 3: Section heading & contextual/header matching
    if not matched_pairs and query_tokens:
        context_scored: List[Tuple[float, ClassifiedTableItem]] = []
        for tbl in all_tables:
            sec_tokens = _tokenize(tbl.section_heading or "")
            hdr_tokens = _tokenize(" ".join(tbl.headers))
            cap_tokens = _tokenize(tbl.caption or "")
            body_tokens = _tokenize(
                " ".join(cell for row in tbl.rows for cell in row)
            )

            sec_hits = len(query_tokens & sec_tokens)
            hdr_hits = len(query_tokens & hdr_tokens)
            cap_hits = len(query_tokens & cap_tokens)
            body_hits = len(query_tokens & body_tokens)

            weighted_score = (sec_hits * 3.0) + (cap_hits * 2.5) + (hdr_hits * 2.0) + (body_hits * 0.6)
            if weighted_score >= 2.0:
                norm_score = min(0.92, round(0.55 + (weighted_score / (len(query_tokens) * 3.0)) * 0.35, 6))
                context_scored.append((norm_score, tbl))

        if context_scored:
            context_scored.sort(key=lambda pair: -pair[0])
            matched_pairs = context_scored[:1]

    # Priority 4: Existing tables FAISS semantic search fallback (read-only)
    if not matched_pairs:
        table_vec_dir = get_document_vector_dir(settings.vector_store_path, document_id) / "tables"
        if (table_vec_dir / "index.faiss").is_file() and (table_vec_dir / "metadata.json").is_file():
            try:
                index, meta_items = load_faiss_index_and_metadata(table_vec_dir)
                q_vec, _ = embed_query(query, model_name=settings.embedding_model_name)
                faiss_hits = search_single_index(index, meta_items, q_vec, top_k=min(max_tables, index.ntotal))
                by_id = {tbl.table_id: tbl for tbl in all_tables}
                for f_score, m_item in faiss_hits:
                    tbl_id = str(m_item.metadata.get("table_id") or "")
                    if tbl_id in by_id and f_score > 0.15:
                        matched_pairs.append((round(float(f_score), 6), by_id[tbl_id]))
            except Exception as exc:
                logger.warning("Table FAISS fallback skipped for '%s': %s", document_id, exc)

    selected_pairs = matched_pairs[:max_tables]
    attachments: List[RagTableAttachment] = []
    sources: List[RagSourceReference] = []
    for rank, (score, tbl) in enumerate(selected_pairs, start=1):
        att = _to_table_attachment(tbl, classified.text)
        attachments.append(att)
        sources.append(
            RagSourceReference(
                rank=rank,
                score=round(float(score), 6),
                page=tbl.page,
                chunk_id=tbl.table_id,
                content_type="table",
                chunking_method="table_structured",
                section_heading=att.caption or att.section_heading,
            )
        )

    return TableRetrievalResult(
        is_table_query=True,
        missing_explicit_number=None,
        tables=attachments,
        sources=sources,
        context_text=_format_table_context(attachments),
    )


def resolve_table_attachments_from_search(
    results: List[SemanticSearchResult],
    settings: Settings,
    max_tables: int = 2,
) -> List[RagTableAttachment]:
    """Resolve complete merged tables referenced by semantic search table-chunk hits."""
    if not results or max_tables <= 0:
        return []

    seen_keys: set[Tuple[str, str]] = set()
    by_doc_cache: Dict[str, ClassifiedDocumentResponse] = {}
    attachments: List[RagTableAttachment] = []

    for hit in results:
        is_table_hit = hit.content_type == "table" or hit.chunk_id.startswith("table_")
        if not is_table_hit:
            continue
        doc_id = hit.document_id
        if not doc_id:
            continue

        # format_table_chunk_text starts with "Table <table_id> (<page_label>)"
        text_match = re.match(r"^\s*Table\s+(table_\d+)\b", hit.text or "")
        raw_table_id = text_match.group(1) if text_match else ""

        try:
            if doc_id not in by_doc_cache:
                by_doc_cache[doc_id] = _load_enriched_classified(doc_id, settings)
            classified = by_doc_cache[doc_id]
        except Exception as exc:
            logger.warning("Could not resolve table attachment for '%s': %s", doc_id, exc)
            continue

        matched_tbl: Optional[ClassifiedTableItem] = None
        if raw_table_id:
            matched_tbl = next((t for t in classified.tables if t.table_id == raw_table_id), None)
        if not matched_tbl and hit.chunk_id.startswith("table_chunk_"):
            try:
                ordinal = int(hit.chunk_id.split("_")[-1]) - 1
                if 0 <= ordinal < len(classified.tables):
                    matched_tbl = classified.tables[ordinal]
            except ValueError:
                matched_tbl = None
        if not matched_tbl:
            matched_tbl = next((t for t in classified.tables if t.page == hit.page), None)
        if not matched_tbl:
            continue

        key = (doc_id, matched_tbl.table_id)
        if key in seen_keys:
            continue
        seen_keys.add(key)

        attachments.append(_to_table_attachment(matched_tbl, classified.text))
        if len(attachments) >= max_tables:
            break

    return attachments
