    import logging
    import re
    from dataclasses import dataclass
    from typing import Dict, List, Optional, Tuple

    from app.core.config import Settings
    from app.schemas.classification import ClassifiedDocumentResponse, ClassifiedImageItem
    from app.schemas.rag import RagImageAttachment, RagSourceReference
    from app.services.semantic_search import embed_query, search_single_index
    from app.vectorstore.image_index import (
        _load_enriched_classified_images,
        extract_cross_references_for_images,
        load_child_image_index,
        load_or_build_image_index,
    )

    logger = logging.getLogger(__name__)

    _EXHIBIT_LABEL_RE = re.compile(
        r"\b((?:exhibit|figure|fig\.?|diagram|photo|plate)\s+(?:[A-Z]\b|\d+(?:[.\-]\d+)*))\b",
        re.IGNORECASE,
    )

    _IMAGE_REQUEST_PATTERNS = (
        _EXHIBIT_LABEL_RE,
        re.compile(
            r"\b(?:show|display|retrieve|get|find|see|view|give|provide|fetch|list)\b.*\b(?:image|images|photo|photos|picture|pictures|diagram|diagrams|figure|figures|exhibit|exhibits|illustration|illustrations)\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"\b(?:image|images|photo|photos|picture|pictures|diagram|figure|exhibit)\s+(?:of|for|about|related\s+to|showing|from|in|under)\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"\b(?:in|from|on|of|about|inside|shown\s+in)\s+(?:this|the)\s+(?:diagram|figure|exhibit|illustration|chart)\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"\b(?:diagram|figure|exhibit)\b.*\b(?:component|function|role|part|loop|work|explain)\b",
            re.IGNORECASE,
        ),
        re.compile(r"\bwellhead\s+compressor\s+image\b", re.IGNORECASE),
    )

    _EXPLANATORY_DIAGRAM_RE = re.compile(
        r"\b(?:what|how|why|explain|function|role|purpose|describe|does|work|works)\b",
        re.IGNORECASE,
    )

    _IMAGE_STOPWORDS = {
        "a", "an", "the", "of", "for", "in", "on", "to", "with", "under", "below",
        "above", "and", "or", "is", "are", "me", "my", "show", "display", "retrieve",
        "get", "find", "see", "view", "give", "provide", "fetch", "list", "all",
        "image", "images", "photo", "photos", "picture", "pictures", "diagram",
        "diagrams", "figure", "figures", "exhibit", "exhibits", "related", "that",
        "does", "not", "exist", "please", "from", "document", "pdf",
    }

    _ALL_IMAGES_HINT_RE = re.compile(r"\b(?:all|every|multiple|list)\b", re.IGNORECASE)
    _MIN_SEMANTIC_IMAGE_SCORE = 0.28


    @dataclass
    class ImageRetrievalResult:
        """Structured result returned by image_retriever for a chat query."""

        is_image_query: bool
        missing_explicit_label: Optional[str]
        images: List[RagImageAttachment]
        sources: List[RagSourceReference]
        context_text: str


    def extract_requested_exhibit_label(query: str) -> Optional[str]:
        """Extract an explicit label like 'Exhibit A', 'Exhibit B', or 'Figure 1' from query."""
        match = _EXHIBIT_LABEL_RE.search(query or "")
        if not match:
            return None
        return re.sub(r"\s+", " ", match.group(1)).strip()


    def is_image_request_query(query: str) -> bool:
        """Detect whether a user query explicitly asks to view or asks about document images/diagrams."""
        cleaned = (query or "").strip()
        if not cleaned:
            return False
        return any(pattern.search(cleaned) for pattern in _IMAGE_REQUEST_PATTERNS)


    def is_explanatory_diagram_query(query: str) -> bool:
        """Detect questions asking how a diagram or its components work (vs purely 'show me Exhibit A')."""
        cleaned = (query or "").strip()
        return bool(cleaned and _EXPLANATORY_DIAGRAM_RE.search(cleaned))


    def _stem(word: str) -> str:
        if len(word) > 4 and word.endswith("s") and not word.endswith("ss"):
            return word[:-1]
        return word


    def _tokenize_image_query(text: str) -> set[str]:
        cleaned = (text or "").lower()
        tokens: set[str] = set()
        # Preserve labeled references like "option c", "exhibit a", "figure 2" as atomic tokens
        for kind, val in re.findall(r"\b(option|exhibit|figure|fig|diagram|table)\s+([a-z0-9]+)\b", cleaned):
            tokens.add(f"{kind}_{val}")
        words = re.findall(r"[a-z0-9]+", cleaned)
        for w in words:
            stripped = re.sub(r"^([a-z]{3,})\d+$", r"\1", w)
            stemmed = _stem(stripped)
            if len(stemmed) > 1 and stemmed not in _IMAGE_STOPWORDS:
                tokens.add(stemmed)
        return tokens


    def _norm_ws(text: str) -> str:
        return re.sub(r"\s+", " ", text or "").strip()


    def _to_image_attachment(
        img: ClassifiedImageItem,
        score: float,
        match_type: str,
    ) -> RagImageAttachment:
        """Build safe API image attachment without exposing local filesystem paths."""
        return RagImageAttachment(
            image_id=img.image_id,
            image_url=img.image_url,
            caption=img.caption,
            exhibit_label=img.exhibit_label,
            page_number=img.page,
            section_heading=img.section_heading,
            document_id=img.document_id,
            document_name=img.document_name,
            nearby_text=img.nearby_text,
            ocr_text=img.ocr_text,
            component_labels=list(img.component_labels or []),
            width=img.width,
            height=img.height,
            score=round(float(score), 6),
            match_type=match_type,
        )


    def _format_image_context(
        images: List[RagImageAttachment],
        cross_refs: Dict[str, List[str]],
    ) -> str:
        """Format matched non-decorative parent image metadata as grounded context for Gemini."""
        if not images:
            return ""
        blocks: List[str] = ["DOCUMENT CONTEXT"]
        for idx, img in enumerate(images, start=1):
            lines = [
                f"SOURCE {idx}",
                f"Page: {img.page_number}",
                "Content Type: Image",
                f"Image ID: {img.image_id}",
            ]
            if img.document_name:
                lines.append(f"Source PDF: {img.document_name}")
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
            refs = cross_refs.get(img.image_id)
            if refs:
                lines.append("Document Cross-References: " + " | ".join(refs))
            blocks.append("\n".join(lines))
        return "\n\n---\n\n".join(blocks)


    def retrieve_images_for_query(
        document_id: str,
        query: str,
        settings: Settings,
        top_k: int = 5,
        force_search: bool = False,
    ) -> ImageRetrievalResult:
        """Retrieve original extracted non-decorative images for a document using priority:
        1. Exact exhibit label match
        2. Exact or strong caption match
        3. Section heading, nearby text, and cross-reference match
        4. Metadata-descriptor semantic FAISS search fallback (thresholded)
        """
        if not force_search and not is_image_request_query(query):
            return ImageRetrievalResult(
                is_image_query=False,
                missing_explicit_label=None,
                images=[],
                sources=[],
                context_text="",
            )

        classified: ClassifiedDocumentResponse = _load_enriched_classified_images(document_id, settings)
        meaningful_images = [img for img in classified.images if not img.is_decorative]
        requested_label = extract_requested_exhibit_label(query)

        if not meaningful_images:
            return ImageRetrievalResult(
                is_image_query=True,
                missing_explicit_label=requested_label,
                images=[],
                sources=[],
                context_text="",
            )

        cross_refs = extract_cross_references_for_images(classified)
        matched_entries: List[Tuple[float, str, ClassifiedImageItem]] = []
        wants_all = bool(_ALL_IMAGES_HINT_RE.search(query))

        # Priority 1: Exact exhibit label match (e.g., "Exhibit A", "Exhibit B", "Exhibit C")
        if requested_label:
            req_lower = requested_label.lower()
            exact = [
                (1.0, "exact_exhibit_label", img)
                for img in meaningful_images
                if (img.exhibit_label or "").strip().lower() == req_lower
                or (img.caption or "").strip().lower().startswith(req_lower)
            ]
            if exact:
                matched_entries = exact
            else:
                # Explicit non-existent exhibit/figure label -> do not return unrelated images
                return ImageRetrievalResult(
                    is_image_query=True,
                    missing_explicit_label=requested_label,
                    images=[],
                    sources=[],
                    context_text="",
                )

        query_tokens = _tokenize_image_query(query)
        norm_query = _norm_ws(query).lower()

        # Reject non-informative / nonexistent negative meta-queries like "image that does not exist"
        if not matched_entries and (not query_tokens or "does not exist" in norm_query or "not exist" in norm_query):
            return ImageRetrievalResult(
                is_image_query=True,
                missing_explicit_label=None,
                images=[],
                sources=[],
                context_text="",
            )

        # Priority 2: Exact or strong caption match
        if not matched_entries and query_tokens:
            cap_scored: List[Tuple[float, str, ClassifiedImageItem]] = []
            for img in meaningful_images:
                cap_text = _norm_ws(img.caption or "").lower()
                if not cap_text:
                    continue
                cap_tokens = _tokenize_image_query(cap_text)
                if not cap_tokens:
                    continue
                overlap = len(query_tokens & cap_tokens) / max(1, len(query_tokens))
                if overlap >= 0.5:
                    score = min(0.98, 0.72 + overlap * 0.25)
                    cap_scored.append((score, "caption_match", img))

            if cap_scored:
                cap_scored.sort(key=lambda item: (-item[0], item[2].page, item[2].image_id))
                best_score = cap_scored[0][0]
                top_label = (cap_scored[0][2].exhibit_label or "").strip().lower()
                if wants_all:
                    matched_entries = cap_scored
                elif top_label:
                    # Keep parts of the same winning exhibit, or genuinely tied exact-score matches
                    matched_entries = [
                        item
                        for item in cap_scored
                        if (item[2].exhibit_label or "").strip().lower() == top_label
                        or item[0] >= best_score - 0.005
                    ]
                else:
                    matched_entries = [
                        item for item in cap_scored if item[0] >= best_score - 0.005
                    ]

        # Priority 3: Child component labels, section heading, nearby text, OCR text (with minimal xref noise)
        if not matched_entries and query_tokens:
            ctx_scored: List[Tuple[float, str, ClassifiedImageItem]] = []
            min_required_hits = 2 if len(query_tokens) >= 2 else 1
            for img in meaningful_images:
                comp_tokens = _tokenize_image_query(" ".join(img.component_labels or []))
                sec_tokens = _tokenize_image_query(img.section_heading or "")
                cap_tokens = _tokenize_image_query(img.caption or "")
                near_tokens = _tokenize_image_query(
                    " ".join(filter(None, [img.nearby_text, img.ocr_text]))
                )
                xref_tokens = _tokenize_image_query(" ".join(cross_refs.get(img.image_id, [])))

                comp_hits = len(query_tokens & comp_tokens)
                cap_hits = len(query_tokens & cap_tokens)
                sec_hits = len(query_tokens & sec_tokens)
                near_hits = len(query_tokens & near_tokens)
                xref_hits = len(query_tokens & xref_tokens)

                direct_hits = len(query_tokens & (comp_tokens | cap_tokens | sec_tokens | near_tokens))
                # Never match an image solely because a summary table row mentions multiple exhibits
                if direct_hits == 0:
                    continue
                if direct_hits < min_required_hits and cap_hits == 0 and comp_hits == 0:
                    continue

                weighted = (
                    comp_hits * 3.8
                    + cap_hits * 3.5
                    + sec_hits * 2.5
                    + near_hits * 2.0
                    + min(xref_hits, 2) * 0.4
                )
                if weighted >= 2.2:
                    norm_score = min(0.95, round(0.55 + (weighted / (len(query_tokens) * 3.5)) * 0.35, 6))
                    m_kind = "child_component_to_parent" if comp_hits > 0 else "contextual_match"
                    ctx_scored.append((norm_score, m_kind, img))

            if ctx_scored:
                ctx_scored.sort(key=lambda item: (-item[0], item[2].page, item[2].image_id))
                best_score = ctx_scored[0][0]
                top_label = (ctx_scored[0][2].exhibit_label or "").strip().lower()
                if wants_all:
                    matched_entries = ctx_scored
                elif top_label:
                    matched_entries = [
                        item
                        for item in ctx_scored
                        if (item[2].exhibit_label or "").strip().lower() == top_label
                        or item[0] >= best_score - 0.005
                    ]
                else:
                    matched_entries = [
                        item for item in ctx_scored if item[0] >= best_score - 0.005
                    ]

        # Priority 4: Parent + Child-to-Parent semantic search via images/index.faiss & children/index.faiss
        if not matched_entries:
            try:
                index, meta_items = load_or_build_image_index(document_id, settings)
                q_vec, _ = embed_query(query, model_name=settings.embedding_model_name)
                by_id = {img.image_id: img for img in meaningful_images}
                best_by_parent: Dict[str, Tuple[float, str, ClassifiedImageItem]] = {}

                parent_hits = search_single_index(
                    index,
                    meta_items,
                    q_vec,
                    top_k=min(max(top_k, len(meaningful_images) if wants_all else top_k), int(index.ntotal)),
                )
                for f_score, m_item in parent_hits:
                    img_id = str(m_item.metadata.get("image_id") or m_item.chunk_id)
                    if img_id in by_id and float(f_score) >= _MIN_SEMANTIC_IMAGE_SCORE:
                        best_by_parent[img_id] = (float(f_score), "semantic_metadata", by_id[img_id])

                child_loaded = load_child_image_index(document_id, settings)
                if child_loaded is not None:
                    c_index, c_meta = child_loaded
                    if int(c_index.ntotal) > 0:
                        c_hits = search_single_index(
                            c_index,
                            c_meta,
                            q_vec,
                            top_k=min(max(top_k * 2, 6), int(c_index.ntotal)),
                        )
                        for c_score, c_item in c_hits:
                            parent_id = str(c_item.metadata.get("parent_image_id") or c_item.chunk_id)
                            if parent_id in by_id and float(c_score) >= _MIN_SEMANTIC_IMAGE_SCORE:
                                prev_hit = best_by_parent.get(parent_id)
                                if prev_hit is None or float(c_score) > prev_hit[0]:
                                    best_by_parent[parent_id] = (
                                        float(c_score),
                                        "child_component_to_parent",
                                        by_id[parent_id],
                                    )

                semantic_hits = sorted(
                    best_by_parent.values(),
                    key=lambda item: (-item[0], item[2].page, item[2].image_id),
                )
                if semantic_hits:
                    top_score = semantic_hits[0][0]
                    top_label = (semantic_hits[0][2].exhibit_label or "").strip().lower()
                    if wants_all:
                        matched_entries = semantic_hits
                    elif top_label:
                        matched_entries = [
                            item
                            for item in semantic_hits
                            if (item[2].exhibit_label or "").strip().lower() == top_label
                            or item[0] >= top_score - 0.005
                        ]
                    else:
                        matched_entries = [semantic_hits[0]]
            except Exception as exc:
                logger.warning("Image semantic search fallback failed for '%s': %s", document_id, exc)

        selected = matched_entries[: max(1, top_k)]
        attachments: List[RagImageAttachment] = []
        sources: List[RagSourceReference] = []
        for rank, (score, m_type, img) in enumerate(selected, start=1):
            att = _to_image_attachment(img, score=score, match_type=m_type)
            attachments.append(att)
            sources.append(
                RagSourceReference(
                    rank=rank,
                    score=round(float(score), 6),
                    page=img.page,
                    chunk_id=img.image_id,
                    content_type="image",
                    chunking_method="image_metadata",
                    section_heading=img.caption or img.section_heading,
                )
            )

        return ImageRetrievalResult(
            is_image_query=True,
            missing_explicit_label=None,
            images=attachments,
            sources=sources,
            context_text=_format_image_context(attachments, cross_refs),
        )
