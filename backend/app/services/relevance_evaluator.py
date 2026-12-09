import hashlib
import importlib.util
import json
import logging
import math
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import faiss
import numpy as np

from app.chunking.pipeline import chunk_document
from app.chunking.stats import METHOD_LABELS
from app.chunking.storage import (
    get_document_chunk_dir,
    load_chunk_summary,
    load_document_chunks,
)
from app.chunking.text_chunkers import split_sentences
from app.classification.classifier import classify_document
from app.classification.storage import load_classified_document
from app.core.config import Settings
from app.db.database import get_relevance_evaluation_from_db, upsert_relevance_evaluation
from app.embeddings.embedder import embed_texts
from app.embeddings.pipeline import _build_metadata_items, get_document_vector_dir
from app.extraction.storage import load_document_summary
from app.schemas.chunking import ALL_CHUNKING_METHODS, DocumentChunkingResponse
from app.schemas.classification import ClassifiedDocumentResponse
from app.schemas.embeddings import VectorMetadataItem
from app.schemas.evaluation import (
    ChunkRelevanceRating,
    DocumentRelevanceEvaluationResponse,
    MethodRelevanceResult,
    QuestionRelevanceResult,
    RelevanceEvaluationRequest,
)
from app.schemas.search import SemanticSearchRequest, SemanticSearchResult
from app.services.chunking_evaluator import evaluate_document_chunking
from app.services.gemini_service import (
    GeminiConfigurationError,
    GeminiServiceError,
    generate_structured_json_response,
)
from app.services.semantic_search import search_document
from app.vectorstore.faiss_store import (
    build_and_save_faiss_index,
    load_faiss_index_and_metadata,
)

logger = logging.getLogger(__name__)

DEFAULT_QUESTION_COUNT = 5
MAX_QUESTION_COUNT = 20
DEFAULT_TOP_K = 3
RELEVANCE_METHODOLOGY_VERSION = "v3.0"
QUESTION_SET_VERSION = "v3.0"

FAST_LOCAL_METHODOLOGY_NOTE = (
    "Relevance estimate computed locally from calibrated MiniLM-L6-v2 cosine similarity, "
    "rank-aware DCG weighting across Top-K passages, non-stopword query term/bigram coverage, "
    "and retrieval contrast above document baseline. Measures retrieval relevance estimate only, "
    "not final LLM answer accuracy."
)

_GENERIC_HEADINGS = {
    "contents",
    "table of contents",
    "references",
    "bibliography",
    "acknowledgements",
    "acknowledgments",
    "glossary",
    "abbreviations",
    "index",
    "appendix",
    "appendices",
}

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "by", "do", "does",
    "for", "from", "how", "in", "is", "it", "its", "of", "on", "or", "that",
    "the", "their", "these", "this", "to", "what", "when", "where", "which",
    "with", "according", "document", "described", "explain", "explained",
    "given", "provide", "provided", "section", "specific", "state", "values",
}

_DEFINITION_RE = re.compile(
    r"\b([A-Z][A-Za-z0-9/\- ]{2,45}?)\s+(?:is defined as|refers to|means|consists of|is a|are defined as)\b"
)
_ACRONYM_RE = re.compile(r"\b([A-Z][A-Za-z0-9 \-]{3,42})\s+\(([A-Z]{2,8})\)")
_PROCEDURE_RE = re.compile(
    r"\b(?:procedure|step|steps|install|operate|operation|inspect|inspection|monitor|monitoring|calibrate|calibration|maintain|maintenance|control|prevent|conduct|measure|measurement|repair|survey)\b",
    re.IGNORECASE,
)
_CALC_RE = re.compile(
    r"(?:\b(?:calculate|calculation|equation|formula|factor|rate|threshold|minimum|maximum|limit|percentage|ratio)\b|=|\d+(?:\.\d+)?\s*(?:%|ppm|psi|kpa|m3|kg|tons?|days?|hours?|scf|gpm|btu))",
    re.IGNORECASE,
)

_BLIND_EVALUATOR_SYSTEM_INSTRUCTION = """You are a strict, objective retrieval relevance evaluator for a Retrieval-Augmented Generation (RAG) system.

Your task is to judge whether each retrieved document passage provides actual answer-bearing evidence to answer the user's question.
You do not know and must not assume which retrieval or chunking method produced any passage.

Evaluate each numbered passage independently using this exact 0-5 relevance rubric:
- 5: Directly and completely answers the question with clear facts, values, definitions, or steps.
- 4: Highly relevant and contains most required answer-bearing information.
- 3: Partially relevant and contains useful factual details toward answering the question.
- 2: Slightly relevant with limited useful context.
- 1: Mostly unrelated, or mentions topic keywords/headings without substantively answering the question.
- 0: Completely irrelevant.

Strict Anti-Keyword Rules:
1. Do NOT reward mere keyword overlap, shared terminology, or bare section headings without explanatory or factual answer-bearing substance.
2. Vector similarity is separate from relevance — judge strictly on whether a human reader could answer the question from the passage.
3. If a passage only mentions words from the question in passing without providing facts, steps, definitions, or numbers that answer it, assign 0 or 1.
4. Return ONLY valid JSON with no markdown commentary following this schema:
{
  "ratings": [
    {
      "chunk_index": 1,
      "rating": 4,
      "rationale": "One concise sentence citing what answer-bearing evidence is present or missing."
    }
  ]
}
5. Include exactly one entry in "ratings" for every numbered [Chunk N] in the prompt, with integer "rating" from 0 to 5."""

_FLASHRANK_RANKER: Optional[Any] = None
_FLASHRANK_CHECKED: bool = False


def _get_optional_flashrank_ranker() -> Optional[Any]:
    """Return a cached FlashRank Ranker only if the package is already installed locally."""
    global _FLASHRANK_RANKER, _FLASHRANK_CHECKED
    if _FLASHRANK_CHECKED:
        return _FLASHRANK_RANKER
    _FLASHRANK_CHECKED = True
    if importlib.util.find_spec("flashrank") is None:
        return None
    try:
        from flashrank import Ranker  # type: ignore[import-not-found]

        _FLASHRANK_RANKER = Ranker(model_name="ms-marco-TinyBERT-L-2-v2")
    except Exception as exc:
        logger.info("FlashRank not active; continuing with fast local multi-signal scorer: %s", exc)
        _FLASHRANK_RANKER = None
    return _FLASHRANK_RANKER


def _try_flashrank_rerank_scores(question: str, passage_texts: List[str]) -> Optional[List[float]]:
    """Compute normalized 0-100 FlashRank scores if FlashRank is available, else None."""
    ranker = _get_optional_flashrank_ranker()
    if ranker is None or not passage_texts:
        return None
    try:
        from flashrank import RerankRequest  # type: ignore[import-not-found]

        passages = [{"id": i, "text": txt} for i, txt in enumerate(passage_texts)]
        ranked = ranker.rerank(RerankRequest(query=question, passages=passages))
        by_id = {int(item["id"]): float(item["score"]) * 100.0 for item in ranked}
        return [round(max(0.0, min(100.0, by_id.get(i, 0.0))), 2) for i in range(len(passage_texts))]
    except Exception as exc:
        logger.debug("FlashRank rerank skipped: %s", exc)
        return None


def get_relevance_evaluation_file(chunk_outputs_root: Path, document_id: str) -> Path:
    """Return path to the persisted context relevance evaluation JSON for a document."""
    return get_document_chunk_dir(chunk_outputs_root, document_id) / "relevance_evaluation.json"


def _load_or_classify_document(document_id: str, settings: Settings) -> ClassifiedDocumentResponse:
    try:
        return load_classified_document(settings.extracted_storage_path, document_id)
    except FileNotFoundError:
        return classify_document(document_id=document_id, settings=settings)


def _content_tokens(text: str) -> set[str]:
    tokens = set(re.findall(r"[a-z0-9]+", (text or "").lower()))
    return {t for t in tokens if len(t) > 2 and t not in _STOPWORDS}


def _ordered_content_tokens(text: str) -> List[str]:
    raw = re.findall(r"[a-z0-9]+", (text or "").lower())
    return [t for t in raw if len(t) > 2 and t not in _STOPWORDS]


def _jaccard_similarity(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    union = len(a | b)
    return (len(a & b) / union) if union else 0.0


def _short_topic_phrase(sentence: str, max_words: int = 10) -> str:
    cleaned = re.sub(r"\s+", " ", sentence).strip().rstrip(".!?:;")
    words = cleaned.split()
    if len(words) <= max_words:
        return cleaned
    return " ".join(words[:max_words]) + "..."


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _resolve_weights(
    request: Optional[RelevanceEvaluationRequest],
    settings: Settings,
) -> Tuple[float, float]:
    raw_rel = (
        request.relevance_weight
        if request is not None and request.relevance_weight is not None
        else settings.selection_relevance_weight
    )
    raw_str = (
        request.structural_weight
        if request is not None and request.structural_weight is not None
        else settings.selection_structural_weight
    )
    total = float(raw_rel) + float(raw_str)
    if total <= 0.0:
        raise ValueError("Sum of relevance_weight and structural_weight must be greater than 0.")
    return round(float(raw_rel) / total, 4), round(float(raw_str) / total, 4)


def _compute_evaluation_context(
    document_id: str,
    settings: Settings,
    questions: List[str],
    top_k: int,
    evaluation_mode: str,
    relevance_weight: float,
    structural_weight: float,
) -> Dict[str, str]:
    """Compute deterministic hashes for cache validation and configuration invalidation."""
    try:
        doc_summary = load_document_summary(settings.extracted_storage_path, document_id)
        file_hash = doc_summary.file_sha256 or f"pages:{doc_summary.total_pages}:text:{doc_summary.text_items}"
    except FileNotFoundError:
        file_hash = document_id

    try:
        chunk_summary = load_chunk_summary(settings.chunk_outputs_path, document_id)
        params_json = json.dumps(chunk_summary.parameters.model_dump(mode="json"), sort_keys=True)
    except FileNotFoundError:
        params_json = "default-params"

    try:
        structural_eval = evaluate_document_chunking(document_id=document_id, settings=settings)
        chunks_fp = structural_eval.chunks_fingerprint
    except FileNotFoundError:
        chunks_fp = "no-chunks"

    document_content_hash = _sha256_text(f"{file_hash}|{chunks_fp}")
    chunking_config_hash = _sha256_text(params_json)
    embedding_model = settings.embedding_model_name

    fp_payload = json.dumps(
        {
            "document_content_hash": document_content_hash,
            "chunking_config_hash": chunking_config_hash,
            "embedding_model": embedding_model,
            "top_k": top_k,
            "questions": questions,
            "evaluation_mode": evaluation_mode,
            "relevance_weight": round(relevance_weight, 4),
            "structural_weight": round(structural_weight, 4),
            "methodology_version": RELEVANCE_METHODOLOGY_VERSION,
            "question_set_version": QUESTION_SET_VERSION,
        },
        sort_keys=True,
    )
    return {
        "document_content_hash": document_content_hash,
        "chunking_config_hash": chunking_config_hash,
        "embedding_model": embedding_model,
        "evaluation_fingerprint": _sha256_text(fp_payload),
    }


def load_cached_relevance_evaluation(
    settings: Settings,
    document_id: str,
) -> Optional[DocumentRelevanceEvaluationResponse]:
    """Load persisted evaluation from disk JSON, falling back cleanly to SQLite."""
    rel_file = get_relevance_evaluation_file(settings.chunk_outputs_path, document_id)
    if rel_file.is_file():
        try:
            raw = json.loads(rel_file.read_text(encoding="utf-8"))
            return DocumentRelevanceEvaluationResponse.model_validate(raw)
        except Exception as exc:
            logger.warning("Failed to load JSON relevance cache for '%s': %s", document_id, exc)

    return get_relevance_evaluation_from_db(settings.sqlite_db_file, document_id)


def build_representative_questions(
    document_id: str,
    settings: Settings,
    max_questions: Optional[int] = None,
) -> List[str]:
    """Deterministically build diverse, non-overlapping representative questions (~5 by default)."""
    resolved_max = max_questions if max_questions is not None else settings.relevance_eval_questions_count
    target_count = max(1, min(resolved_max, MAX_QUESTION_COUNT))
    classified = _load_or_classify_document(document_id, settings)
    doc_label = classified.document_name or document_id

    clean_items = [
        it for it in classified.text if not it.is_boilerplate and (it.text or "").strip()
    ]

    sec_candidates: List[str] = []
    def_candidates: List[str] = []
    proc_candidates: List[str] = []
    media_candidates: List[str] = []
    calc_candidates: List[str] = []
    fact_candidates: List[str] = []

    seen_headings: set[str] = set()
    heading_chars: Dict[str, int] = {}
    heading_page: Dict[str, int] = {}
    heading_order: List[str] = []

    for item in clean_items:
        heading = re.sub(r"\s+", " ", (item.section_heading or "")).strip()
        if heading and len(heading) >= 4 and heading.lower() not in _GENERIC_HEADINGS:
            if heading not in seen_headings:
                seen_headings.add(heading)
                heading_order.append(heading)
                heading_chars[heading] = 0
                heading_page[heading] = item.page
            heading_chars[heading] += len(item.text or "")

        sentences = split_sentences(item.text) or [item.text]
        ctx_prefix = f"in section '{heading}'" if heading else f"on page {item.page}"
        for sent in sentences:
            s_clean = re.sub(r"\s+", " ", sent).strip()
            if len(s_clean) < 45:
                continue

            def_m = _DEFINITION_RE.search(s_clean)
            acr_m = _ACRONYM_RE.search(s_clean)
            if def_m:
                term = def_m.group(1).strip(" ,;:-")
                if 2 <= len(term) <= 45:
                    def_candidates.append(
                        f"How is '{term}' defined or explained {ctx_prefix}?"
                    )
            elif acr_m:
                term = f"{acr_m.group(1).strip()} ({acr_m.group(2).strip()})"
                def_candidates.append(
                    f"What does {term} refer to and how is it applied {ctx_prefix}?"
                )

            if _CALC_RE.search(s_clean):
                calc_candidates.append(
                    f"What calculation, measurement factor, or quantitative threshold is specified {ctx_prefix} regarding '{_short_topic_phrase(s_clean, 9)}'?"
                )

            if _PROCEDURE_RE.search(s_clean):
                proc_candidates.append(
                    f"What technical procedure, control mechanism, or operational step is described {ctx_prefix} for '{_short_topic_phrase(s_clean, 9)}'?"
                )

            if len(s_clean) >= 75:
                fact_candidates.append(
                    f"What specific technical requirements or facts are stated {ctx_prefix} regarding '{_short_topic_phrase(s_clean, 9)}'?"
                )

    for heading in heading_order:
        if heading_chars.get(heading, 0) >= 35:
            p = heading_page.get(heading, 1)
            sec_candidates.append(
                f"What main technical concepts and scope are explained in section '{heading}' (page {p})?"
            )

    for idx, item in enumerate(clean_items):
        line = re.sub(r"\s+", " ", item.text).strip()
        if (
            len(line) <= 90
            and not line.endswith(".")
            and len(line.split()) >= 2
            and line.lower() not in _GENERIC_HEADINGS
            and idx + 1 < len(clean_items)
            and len(clean_items[idx + 1].text.strip()) >= 40
        ):
            sec_candidates.append(
                f"What technical details does '{line}' cover on page {item.page} of {doc_label}?"
            )

    for table in classified.tables:
        label = (table.caption or "").strip()
        if not label and table.table_number:
            label = f"Table {table.table_number}"
        if not label and table.headers:
            header_preview = ", ".join(h.strip() for h in table.headers[:3] if h.strip())
            if header_preview:
                label = f"the table with columns ({header_preview})"
        if label:
            pg = table.page_range or str(table.page)
            media_candidates.append(
                f"What structured data, classifications, or values are presented in {label} (page {pg})?"
            )

    for image in classified.images:
        if image.is_decorative:
            continue
        label = (image.caption or image.exhibit_label or "").strip()
        if label:
            media_candidates.append(
                f"What system components, flows, or relationships are illustrated in {label} (page {image.page})?"
            )

    buckets = [
        sec_candidates,
        def_candidates,
        proc_candidates,
        media_candidates,
        calc_candidates,
        fact_candidates,
    ]

    selected: List[str] = []
    selected_token_sets: List[set[str]] = []

    def _try_add(candidate: str, max_jaccard: float = 0.55) -> bool:
        cleaned = re.sub(r"\s+", " ", candidate).strip()
        if not cleaned:
            return False
        toks = _content_tokens(cleaned)
        for existing_toks in selected_token_sets:
            if _jaccard_similarity(toks, existing_toks) >= max_jaccard:
                return False
        selected.append(cleaned)
        selected_token_sets.append(toks)
        return True

    pointers = [0] * len(buckets)
    progress = True
    while len(selected) < target_count and progress:
        progress = False
        for b_idx, bucket in enumerate(buckets):
            while pointers[b_idx] < len(bucket):
                cand = bucket[pointers[b_idx]]
                pointers[b_idx] += 1
                progress = True
                if _try_add(cand, max_jaccard=0.55):
                    break
            if len(selected) >= target_count:
                break

    if len(selected) < target_count:
        for bucket in buckets:
            for cand in bucket:
                if len(selected) >= target_count:
                    break
                _try_add(cand, max_jaccard=0.72)

    fallbacks = [
        f"What is the primary technical purpose and scope of {doc_label}?",
        f"What equipment types, systems, or components are evaluated in {doc_label}?",
        f"What key definitions or abbreviations are introduced in {doc_label}?",
        f"What measurement, monitoring, or inspection procedures are specified in {doc_label}?",
        f"What calculations, emission factors, or quantitative limits are provided in {doc_label}?",
    ]
    for fb in fallbacks:
        if len(selected) >= min(target_count, max(len(selected), 3)):
            break
        _try_add(fb, max_jaccard=0.75)

    return selected[:target_count]


def _ensure_all_eight_method_indexes_batched(
    document_id: str,
    settings: Settings,
    chunk_data: Optional[DocumentChunkingResponse] = None,
) -> Dict[str, Tuple[faiss.Index, List[VectorMetadataItem], np.ndarray]]:
    """Load cached per-method FAISS indexes or batch-embed missing methods once (deduplicating texts)."""
    doc_vector_dir = get_document_vector_dir(settings.vector_store_path, document_id)
    loaded: Dict[str, Tuple[faiss.Index, List[VectorMetadataItem], np.ndarray]] = {}
    missing_methods: List[str] = []

    for method in ALL_CHUNKING_METHODS:
        method_dir = doc_vector_dir / method
        if (method_dir / "index.faiss").is_file() and (method_dir / "metadata.json").is_file():
            try:
                index, meta = load_faiss_index_and_metadata(method_dir)
                if int(index.ntotal) == len(meta):
                    if int(index.ntotal) > 0:
                        vecs = np.asarray(index.reconstruct_n(0, int(index.ntotal)), dtype=np.float32)
                    else:
                        vecs = np.empty((0, int(index.d)), dtype=np.float32)
                    loaded[method] = (index, meta, vecs)
                    continue
            except Exception as exc:
                logger.warning("Rebuilding invalid method store '%s' for '%s': %s", method, document_id, exc)
        missing_methods.append(method)

    if not missing_methods:
        return loaded

    if chunk_data is None:
        try:
            chunk_data = load_document_chunks(settings.chunk_outputs_path, document_id)
        except FileNotFoundError:
            chunk_data = chunk_document(document_id=document_id, settings=settings)

    model_name = settings.embedding_model_name
    effective_batch = settings.embedding_batch_size

    # Deduplicate identical chunk texts across missing methods so embeddings are computed once
    per_method_pairs: Dict[str, List[Tuple[Any, str]]] = {}
    unique_texts: List[str] = []
    seen_texts: Dict[str, int] = {}

    for method in missing_methods:
        raw_chunks = chunk_data.text_chunks.get(method, [])
        valid_pairs = [(c, c.content.strip()) for c in raw_chunks if c.content and c.content.strip()]
        per_method_pairs[method] = valid_pairs
        for _chunk, txt in valid_pairs:
            if txt not in seen_texts:
                seen_texts[txt] = len(unique_texts)
                unique_texts.append(txt)

    if unique_texts:
        unique_vectors, dim = embed_texts(
            texts=unique_texts,
            model_name=model_name,
            batch_size=effective_batch,
            normalize=True,
        )
    else:
        _, dim = embed_texts(texts=[], model_name=model_name, batch_size=effective_batch, normalize=True)
        unique_vectors = np.empty((0, dim), dtype=np.float32)

    for method in missing_methods:
        pairs = per_method_pairs[method]
        valid_chunks = [p[0] for p in pairs]
        texts = [p[1] for p in pairs]
        if texts:
            indices = [seen_texts[t] for t in texts]
            vectors = np.ascontiguousarray(unique_vectors[indices], dtype=np.float32)
        else:
            vectors = np.empty((0, dim), dtype=np.float32)

        meta_items = _build_metadata_items(
            chunks=valid_chunks,
            texts=texts,
            content_type="text",
            chunking_method=method,
            model_name=model_name,
            dimension=dim,
            seen_ids=set(),
        )
        method_dir = doc_vector_dir / method
        build_and_save_faiss_index(vectors, meta_items, method_dir)
        reloaded_idx, reloaded_meta = load_faiss_index_and_metadata(method_dir)
        loaded[method] = (reloaded_idx, reloaded_meta, vectors)

    return loaded


def _chunk_preview(text: str, limit: int = 240) -> str:
    compact = re.sub(r"\s+", " ", text or "").strip()
    if len(compact) <= limit:
        return compact
    return compact[:limit].rstrip() + "..."


def _compute_lexical_coverage(
    q_tokens: List[str],
    passage_text: str,
) -> float:
    """Compute query non-stopword unigram + bigram coverage in a retrieved passage (0-100)."""
    if not q_tokens:
        return 0.0
    p_tokens = set(_ordered_content_tokens(passage_text))
    if not p_tokens:
        return 0.0
    q_unique = set(q_tokens)
    uni_recall = len(q_unique & p_tokens) / len(q_unique)

    if len(q_tokens) >= 2:
        q_bigrams = {(q_tokens[i], q_tokens[i + 1]) for i in range(len(q_tokens) - 1)}
        p_ordered = _ordered_content_tokens(passage_text)
        p_bigrams = {(p_ordered[i], p_ordered[i + 1]) for i in range(len(p_ordered) - 1)}
        bi_recall = len(q_bigrams & p_bigrams) / len(q_bigrams)
        return round((0.70 * uni_recall + 0.30 * bi_recall) * 100.0, 2)

    return round(uni_recall * 100.0, 2)


def _evaluate_fast_local_method(
    method: str,
    method_label: str,
    questions: List[str],
    query_vectors: np.ndarray,
    top_k: int,
    faiss_index: faiss.Index,
    meta_items: List[VectorMetadataItem],
    doc_vectors: np.ndarray,
    total_chunks: int,
    avg_size: float,
    quality_score: float,
    structural_criteria: Dict[str, Any],
    rel_w: float,
    str_w: float,
) -> MethodRelevanceResult:
    """Evaluate one chunking method rapidly using FAISS search, calibrated similarity, coverage, and contrast."""
    n_docs = int(faiss_index.ntotal)
    if n_docs == 0 or len(meta_items) == 0:
        q_results = [
            QuestionRelevanceResult(
                question=q,
                evaluated_chunks=0,
                valid_ratings_count=0,
                sum_ratings=None,
                max_possible_ratings=0,
                relevance_score_pct=None,
                status="no_chunks",
                error_message="No text chunks available in this method's index.",
                chunk_ratings=[],
            )
            for q in questions
        ]
        return MethodRelevanceResult(
            method_name=method,
            method_label=method_label,
            total_chunks=total_chunks,
            average_chunk_size=round(avg_size, 2),
            overall_quality_score=round(quality_score, 2),
            structural_criterion_scores=structural_criteria,
            sum_ratings=None,
            max_possible_ratings=0,
            valid_questions_count=0,
            total_questions_count=len(questions),
            context_relevance_score_pct=None,
            weighted_selection_score=None,
            selection_rank=None,
            status="failed",
            error_message="Method generated zero indexable text chunks.",
            question_results=q_results,
        )

    k = min(top_k, n_docs)
    scores_mat, indices_mat = faiss_index.search(query_vectors, k)
    sim_all = query_vectors @ doc_vectors.T

    question_results: List[QuestionRelevanceResult] = []
    q_scores_pct: List[float] = []
    total_ratings_sum = 0
    total_ratings_max = 0

    for q_idx, question in enumerate(questions):
        sim_row = sim_all[q_idx]
        corpus_mean = float(np.mean(sim_row))
        corpus_std = max(float(np.std(sim_row)), 0.05)

        q_tokens = _ordered_content_tokens(question)
        hit_indices = [int(i) for i in indices_mat[q_idx] if int(i) >= 0]
        hit_scores = [float(s) for s, i in zip(scores_mat[q_idx], indices_mat[q_idx]) if int(i) >= 0]

        if not hit_indices:
            question_results.append(
                QuestionRelevanceResult(
                    question=question,
                    evaluated_chunks=0,
                    valid_ratings_count=0,
                    sum_ratings=None,
                    max_possible_ratings=0,
                    relevance_score_pct=None,
                    status="no_chunks",
                    error_message="No text chunks retrieved.",
                    chunk_ratings=[],
                )
            )
            continue

        passage_texts = [meta_items[idx].text for idx in hit_indices]
        flashrank_pcts = _try_flashrank_rerank_scores(question, passage_texts)

        chunk_ratings: List[ChunkRelevanceRating] = []
        dcg_num = 0.0
        dcg_den = 0.0
        q_sum_5 = 0

        for pos, (doc_idx, raw_cos) in enumerate(zip(hit_indices, hit_scores), start=1):
            item = meta_items[doc_idx]
            # Calibrated similarity estimate in [0, 100] over realistic [0.15, 0.80] cosine range
            cosine_comp = round(max(0.0, min(1.0, (raw_cos - 0.15) / 0.65)) * 100.0, 2)
            cov_comp = _compute_lexical_coverage(q_tokens, item.text)
            z_score = (raw_cos - corpus_mean) / corpus_std
            contrast_comp = round(100.0 / (1.0 + math.exp(-1.1 * (z_score - 0.6))), 2)

            base_rel = 0.50 * cosine_comp + 0.25 * cov_comp + 0.25 * contrast_comp
            if flashrank_pcts is not None:
                chunk_rel = round(0.75 * base_rel + 0.25 * flashrank_pcts[pos - 1], 2)
                fr_note = f", rerank {flashrank_pcts[pos - 1]:.1f}"
            else:
                chunk_rel = round(base_rel, 2)
                fr_note = ""

            rating_0_5 = min(5, max(0, int(round(chunk_rel / 20.0))))
            dcg_w = 1.0 / math.log2(pos + 1.0)
            dcg_num += dcg_w * chunk_rel
            dcg_den += dcg_w
            q_sum_5 += rating_0_5

            chunk_ratings.append(
                ChunkRelevanceRating(
                    rank=pos,
                    chunk_id=item.chunk_id,
                    page=item.page,
                    similarity_score=round(raw_cos, 4),
                    relevance_rating=rating_0_5,
                    chunk_relevance_score=chunk_rel,
                    cosine_component=cosine_comp,
                    coverage_component=cov_comp,
                    contrast_component=contrast_comp,
                    rationale=(
                        f"Calibrated cosine {cosine_comp:.1f}, term coverage {cov_comp:.0f}%, "
                        f"corpus contrast z={z_score:.2f} ({contrast_comp:.1f}){fr_note}."
                    ),
                    chunk_preview=_chunk_preview(item.text),
                )
            )

        q_pct = round(dcg_num / dcg_den, 2) if dcg_den > 0 else 0.0
        q_scores_pct.append(q_pct)
        q_max_5 = len(chunk_ratings) * 5
        total_ratings_sum += q_sum_5
        total_ratings_max += q_max_5

        question_results.append(
            QuestionRelevanceResult(
                question=question,
                evaluated_chunks=len(chunk_ratings),
                valid_ratings_count=len(chunk_ratings),
                sum_ratings=q_sum_5,
                max_possible_ratings=q_max_5,
                relevance_score_pct=q_pct,
                status="evaluated",
                error_message=None,
                chunk_ratings=chunk_ratings,
            )
        )

    valid_count = len(q_scores_pct)
    if valid_count == 0:
        return MethodRelevanceResult(
            method_name=method,
            method_label=method_label,
            total_chunks=total_chunks,
            average_chunk_size=round(avg_size, 2),
            overall_quality_score=round(quality_score, 2),
            structural_criterion_scores=structural_criteria,
            sum_ratings=None,
            max_possible_ratings=0,
            valid_questions_count=0,
            total_questions_count=len(questions),
            context_relevance_score_pct=None,
            weighted_selection_score=None,
            selection_rank=None,
            status="failed",
            error_message="No questions yielded valid chunk matches.",
            question_results=question_results,
        )

    method_rel_pct = round(sum(q_scores_pct) / valid_count, 2)
    weighted_score = round((rel_w * method_rel_pct) + (str_w * quality_score), 2)

    return MethodRelevanceResult(
        method_name=method,
        method_label=method_label,
        total_chunks=total_chunks,
        average_chunk_size=round(avg_size, 2),
        overall_quality_score=round(quality_score, 2),
        structural_criterion_scores=structural_criteria,
        sum_ratings=total_ratings_sum,
        max_possible_ratings=total_ratings_max,
        valid_questions_count=valid_count,
        total_questions_count=len(questions),
        context_relevance_score_pct=method_rel_pct,
        weighted_selection_score=weighted_score,
        selection_rank=None,
        status="evaluated",
        error_message=None,
        question_results=question_results,
    )


def _build_blind_relevance_prompt(
    question: str,
    chunks: List[SemanticSearchResult],
) -> str:
    """Format an anonymized evaluation prompt with zero chunking-method identifiers."""
    lines = [
        f"Question: {question}",
        "",
        "Retrieved Passages (anonymized; grade answer-bearing content, not keyword match):",
    ]
    for idx, item in enumerate(chunks, start=1):
        passage_text = (item.text or "").strip()
        if len(passage_text) > 2500:
            passage_text = passage_text[:2500].rstrip() + "..."
        lines.append(f"\n[Chunk {idx}] (Page {item.page})\n{passage_text}")

    lines.append(
        f"\nScore all {len(chunks)} numbered passages above (chunk_index 1 through {len(chunks)}) "
        "using integer ratings 0-5 and return JSON."
    )
    return "\n".join(lines)


def _strip_code_fences(raw_text: str) -> str:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _parse_blind_ratings_json(
    raw_text: str,
    expected_count: int,
) -> Dict[int, Tuple[int, Optional[str]]]:
    """Strictly parse Gemini JSON ratings; raise ValueError on invalid or incomplete output."""
    cleaned = _strip_code_fences(raw_text)
    if not cleaned:
        raise ValueError("Relevance evaluator returned an empty response.")

    try:
        payload = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Relevance evaluator returned invalid JSON: {exc.msg}") from exc

    if not isinstance(payload, dict) or not isinstance(payload.get("ratings"), list):
        raise ValueError("Relevance evaluator JSON must be an object containing a 'ratings' list.")

    parsed: Dict[int, Tuple[int, Optional[str]]] = {}
    for entry in payload["ratings"]:
        if not isinstance(entry, dict):
            raise ValueError("Each entry in 'ratings' must be a JSON object.")
        idx = entry.get("chunk_index")
        rating = entry.get("rating")
        rationale_raw = entry.get("rationale")

        if isinstance(idx, bool) or not isinstance(idx, int):
            raise ValueError(f"Invalid chunk_index '{idx}' in relevance evaluator output.")
        if idx < 1 or idx > expected_count:
            raise ValueError(
                f"chunk_index {idx} is out of expected range 1..{expected_count}."
            )
        if isinstance(rating, bool) or not isinstance(rating, int) or rating < 0 or rating > 5:
            raise ValueError(
                f"Invalid relevance rating '{rating}' for chunk_index {idx}; expected integer 0..5."
            )

        rationale = str(rationale_raw).strip() if rationale_raw is not None else None
        parsed[idx] = (rating, rationale or None)

    missing = [i for i in range(1, expected_count + 1) if i not in parsed]
    if missing:
        raise ValueError(
            f"Relevance evaluator response omitted ratings for chunk index(es): {missing}."
        )
    return parsed


def _evaluate_question_chunks_blind(
    question: str,
    chunks: List[SemanticSearchResult],
    settings: Settings,
) -> Dict[int, Tuple[int, Optional[str]]]:
    """Run blind Gemini structured JSON scoring on retrieved chunks for one question."""
    user_prompt = _build_blind_relevance_prompt(question, chunks)
    raw_json = generate_structured_json_response(
        system_instruction=_BLIND_EVALUATOR_SYSTEM_INSTRUCTION,
        user_prompt=user_prompt,
        api_key=settings.gemini_api_key,
        model_name=settings.gemini_model,
        timeout_seconds=max(float(settings.gemini_timeout_seconds), 45.0),
        fallback_models=settings.gemini_fallback_model_list,
    )
    return _parse_blind_ratings_json(raw_json, expected_count=len(chunks))


def _save_relevance_evaluation(
    settings: Settings,
    evaluation: DocumentRelevanceEvaluationResponse,
) -> None:
    to_persist = evaluation.model_copy(
        update={"cache_source": "cached", "is_stale": False, "stale_reason": None}
    )
    rel_file = get_relevance_evaluation_file(settings.chunk_outputs_path, evaluation.document_id)
    rel_file.parent.mkdir(parents=True, exist_ok=True)
    rel_file.write_text(to_persist.model_dump_json(indent=2), encoding="utf-8")
    try:
        upsert_relevance_evaluation(settings.sqlite_db_file, to_persist)
    except Exception as exc:
        logger.warning(
            "Could not persist relevance evaluation in SQLite for '%s': %s",
            evaluation.document_id,
            exc,
        )


def _check_staleness(
    cached: DocumentRelevanceEvaluationResponse,
    settings: Settings,
) -> DocumentRelevanceEvaluationResponse:
    """Compare cached fingerprint against current document, chunking, embedding, and weight config."""
    ctx = _compute_evaluation_context(
        document_id=cached.document_id,
        settings=settings,
        questions=cached.questions,
        top_k=cached.top_k,
        evaluation_mode=cached.evaluation_mode,
        relevance_weight=cached.relevance_weight,
        structural_weight=cached.structural_weight,
    )
    reasons: List[str] = []
    if cached.methodology_version != RELEVANCE_METHODOLOGY_VERSION:
        reasons.append(f"Evaluation methodology updated ({cached.methodology_version} -> {RELEVANCE_METHODOLOGY_VERSION}).")
    if cached.question_set_version != QUESTION_SET_VERSION:
        reasons.append(f"Question set version updated ({cached.question_set_version} -> {QUESTION_SET_VERSION}).")
    if cached.document_content_hash and cached.document_content_hash != ctx["document_content_hash"]:
        reasons.append("Document content or chunk data changed since this evaluation.")
    elif cached.chunking_config_hash and cached.chunking_config_hash != ctx["chunking_config_hash"]:
        reasons.append("Chunking parameters changed since this evaluation.")
    if cached.embedding_model and cached.embedding_model != ctx["embedding_model"]:
        reasons.append(f"Embedding model changed ({cached.embedding_model} -> {ctx['embedding_model']}).")
    if not cached.evaluation_fingerprint or cached.evaluation_fingerprint != ctx["evaluation_fingerprint"]:
        if not reasons:
            reasons.append("Evaluation configuration or weights changed since this cached run.")

    return cached.model_copy(
        update={
            "cache_source": "cached",
            "is_stale": bool(reasons),
            "stale_reason": " ".join(reasons) if reasons else None,
        }
    )


def get_relevance_evaluation_status(
    document_id: str,
    settings: Settings,
) -> DocumentRelevanceEvaluationResponse:
    """Return persisted PDF-wise evaluation immediately without re-evaluating."""
    classified = _load_or_classify_document(document_id, settings)
    cached = load_cached_relevance_evaluation(settings, document_id)
    if cached is not None:
        return _check_staleness(cached, settings)

    default_questions = build_representative_questions(
        document_id, settings, max_questions=settings.relevance_eval_questions_count
    )
    rel_w, str_w = _resolve_weights(None, settings)
    top_k = settings.relevance_eval_top_k
    ctx = _compute_evaluation_context(
        document_id, settings, default_questions, top_k=top_k,
        evaluation_mode="fast_local", relevance_weight=rel_w, structural_weight=str_w,
    )
    return DocumentRelevanceEvaluationResponse(
        document_id=document_id,
        document_name=classified.document_name,
        evaluated_at=None,
        top_k=top_k,
        questions=default_questions,
        evaluation_mode="fast_local",
        evaluation_duration_ms=None,
        relevance_weight=rel_w,
        structural_weight=str_w,
        overall_average_relevance_pct=None,
        best_method_by_relevance=None,
        best_method_label=None,
        best_relevance_score_pct=None,
        best_method_by_selection=None,
        best_selection_method_label=None,
        best_selection_score=None,
        scoring_methodology_note=FAST_LOCAL_METHODOLOGY_NOTE,
        status="not_evaluated",
        warning=None,
        cache_source="none",
        is_stale=False,
        stale_reason=None,
        evaluation_fingerprint=ctx["evaluation_fingerprint"],
        document_content_hash=ctx["document_content_hash"],
        chunking_config_hash=ctx["chunking_config_hash"],
        embedding_model=ctx["embedding_model"],
        methodology_version=RELEVANCE_METHODOLOGY_VERSION,
        question_set_version=QUESTION_SET_VERSION,
        completed_questions_count=0,
        total_method_questions_count=len(default_questions) * len(ALL_CHUNKING_METHODS),
        methods=[],
    )


def evaluate_chunking_relevance(
    document_id: str,
    settings: Settings,
    request: Optional[RelevanceEvaluationRequest] = None,
) -> DocumentRelevanceEvaluationResponse:
    """Evaluate Context Relevance + Weighted PDF Chunking Selection Score across all 8 methods."""
    t_start = time.perf_counter()
    classified = _load_or_classify_document(document_id, settings)

    top_k = request.top_k if request is not None else settings.relevance_eval_top_k
    refresh = request.refresh if request is not None else False
    retry_failed_only = request.retry_failed_only if request is not None else False
    evaluation_mode = request.evaluation_mode if request is not None else "fast_local"
    rel_w, str_w = _resolve_weights(request, settings)

    existing_saved = load_cached_relevance_evaluation(settings, document_id)

    if request is not None and request.questions is not None:
        questions = [
            re.sub(r"\s+", " ", q).strip()
            for q in request.questions
            if isinstance(q, str) and q.strip()
        ]
        if not questions:
            raise ValueError("Provide at least one non-empty evaluation question.")
    elif retry_failed_only and existing_saved is not None and existing_saved.questions:
        questions = list(existing_saved.questions)
        if request is None or request.top_k == 3:
            top_k = existing_saved.top_k
    else:
        questions = build_representative_questions(
            document_id, settings, max_questions=settings.relevance_eval_questions_count
        )

    try:
        chunk_data = load_document_chunks(settings.chunk_outputs_path, document_id)
    except FileNotFoundError:
        chunk_data = chunk_document(document_id=document_id, settings=settings)

    chunk_summary = load_chunk_summary(settings.chunk_outputs_path, document_id)
    structural_eval = evaluate_document_chunking(document_id=document_id, settings=settings)
    structural_by_method = {m.method_name: m for m in structural_eval.methods}
    stats_by_method = {ms.method: ms for ms in chunk_summary.method_stats}

    ctx = _compute_evaluation_context(
        document_id, settings, questions, top_k=top_k,
        evaluation_mode=evaluation_mode, relevance_weight=rel_w, structural_weight=str_w,
    )

    if (
        not refresh
        and not retry_failed_only
        and existing_saved is not None
        and existing_saved.status == "completed"
        and existing_saved.evaluation_fingerprint == ctx["evaluation_fingerprint"]
        and existing_saved.top_k == top_k
        and existing_saved.questions == questions
    ):
        return _check_staleness(existing_saved, settings)

    method_stores = _ensure_all_eight_method_indexes_batched(
        document_id=document_id,
        settings=settings,
        chunk_data=chunk_data,
    )

    method_results: List[MethodRelevanceResult] = []
    config_error_message: Optional[str] = None
    failure_reasons: List[str] = []

    if evaluation_mode == "fast_local":
        # Embed all representative questions once in a single batch
        query_vectors, _ = embed_texts(
            texts=questions,
            model_name=settings.embedding_model_name,
            batch_size=settings.embedding_batch_size,
            normalize=True,
        )
        for method in ALL_CHUNKING_METHODS:
            m_stats = stats_by_method.get(method)
            m_struct = structural_by_method.get(method)
            total_chunks = m_stats.chunk_count if m_stats else (m_struct.total_chunks if m_struct else 0)
            avg_size = float(m_stats.avg_chunk_length) if m_stats else (
                float(m_struct.average_chunk_size) if m_struct else 0.0
            )
            quality_score = float(m_struct.overall_quality_score) if m_struct else 0.0
            structural_criteria = m_struct.individual_criterion_scores if m_struct else {}
            method_label = METHOD_LABELS.get(method, method)

            faiss_idx, meta_items, doc_vecs = method_stores[method]
            method_res = _evaluate_fast_local_method(
                method=method,
                method_label=method_label,
                questions=questions,
                query_vectors=query_vectors,
                top_k=top_k,
                faiss_index=faiss_idx,
                meta_items=meta_items,
                doc_vectors=doc_vecs,
                total_chunks=total_chunks,
                avg_size=avg_size,
                quality_score=quality_score,
                structural_criteria=structural_criteria,
                rel_w=rel_w,
                str_w=str_w,
            )
            method_results.append(method_res)
    else:
        reusable_by_method_q: Dict[Tuple[str, str], QuestionRelevanceResult] = {}
        if retry_failed_only and existing_saved is not None:
            if existing_saved.top_k == top_k and existing_saved.questions == questions:
                for prev_method in existing_saved.methods:
                    for prev_q in prev_method.question_results:
                        if prev_q.status == "evaluated":
                            reusable_by_method_q[(prev_method.method_name, prev_q.question)] = prev_q

        for method in ALL_CHUNKING_METHODS:
            m_stats = stats_by_method.get(method)
            m_struct = structural_by_method.get(method)
            total_chunks = m_stats.chunk_count if m_stats else (m_struct.total_chunks if m_struct else 0)
            avg_size = float(m_stats.avg_chunk_length) if m_stats else (
                float(m_struct.average_chunk_size) if m_struct else 0.0
            )
            quality_score = float(m_struct.overall_quality_score) if m_struct else 0.0
            structural_criteria = m_struct.individual_criterion_scores if m_struct else {}
            method_label = METHOD_LABELS.get(method, method)

            question_results: List[QuestionRelevanceResult] = []
            for question in questions:
                reused_q = reusable_by_method_q.get((method, question))
                if reused_q is not None:
                    question_results.append(reused_q)
                    continue

                search_resp = search_document(
                    document_id=document_id,
                    request=SemanticSearchRequest(
                        query=question,
                        top_k=top_k,
                        chunking_method=method,
                    ),
                    settings=settings,
                )
                retrieved = search_resp.results

                if not retrieved:
                    question_results.append(
                        QuestionRelevanceResult(
                            question=question,
                            evaluated_chunks=0,
                            valid_ratings_count=0,
                            sum_ratings=None,
                            max_possible_ratings=0,
                            relevance_score_pct=None,
                            status="no_chunks",
                            error_message="No text chunks were retrieved for this method and query.",
                            chunk_ratings=[],
                        )
                    )
                    continue

                failed_chunk_stubs = [
                    ChunkRelevanceRating(
                        rank=idx,
                        chunk_id=item.chunk_id,
                        page=item.page,
                        similarity_score=round(float(item.score), 4),
                        relevance_rating=None,
                        rationale=None,
                        chunk_preview=_chunk_preview(item.text),
                    )
                    for idx, item in enumerate(retrieved, start=1)
                ]

                if config_error_message is not None:
                    question_results.append(
                        QuestionRelevanceResult(
                            question=question,
                            evaluated_chunks=len(retrieved),
                            valid_ratings_count=0,
                            sum_ratings=None,
                            max_possible_ratings=len(retrieved) * 5,
                            relevance_score_pct=None,
                            status="failed",
                            error_message=config_error_message,
                            chunk_ratings=failed_chunk_stubs,
                        )
                    )
                    continue

                try:
                    ratings_map = _evaluate_question_chunks_blind(question, retrieved, settings)
                except GeminiConfigurationError as exc:
                    config_error_message = str(exc)
                    failure_reasons.append(config_error_message)
                    question_results.append(
                        QuestionRelevanceResult(
                            question=question,
                            evaluated_chunks=len(retrieved),
                            valid_ratings_count=0,
                            sum_ratings=None,
                            max_possible_ratings=len(retrieved) * 5,
                            relevance_score_pct=None,
                            status="failed",
                            error_message=config_error_message,
                            chunk_ratings=failed_chunk_stubs,
                        )
                    )
                    continue
                except (GeminiServiceError, ValueError) as exc:
                    err_msg = str(exc)
                    failure_reasons.append(err_msg)
                    question_results.append(
                        QuestionRelevanceResult(
                            question=question,
                            evaluated_chunks=len(retrieved),
                            valid_ratings_count=0,
                            sum_ratings=None,
                            max_possible_ratings=len(retrieved) * 5,
                            relevance_score_pct=None,
                            status="failed",
                            error_message=err_msg,
                            chunk_ratings=failed_chunk_stubs,
                        )
                    )
                    continue

                chunk_ratings: List[ChunkRelevanceRating] = []
                q_sum = 0
                for idx, item in enumerate(retrieved, start=1):
                    rating_val, rationale = ratings_map[idx]
                    q_sum += rating_val
                    chunk_ratings.append(
                        ChunkRelevanceRating(
                            rank=idx,
                            chunk_id=item.chunk_id,
                            page=item.page,
                            similarity_score=round(float(item.score), 4),
                            relevance_rating=rating_val,
                            rationale=rationale,
                            chunk_preview=_chunk_preview(item.text),
                        )
                    )

                q_max = len(retrieved) * 5
                q_pct = round((q_sum / q_max) * 100.0, 2) if q_max > 0 else None
                question_results.append(
                    QuestionRelevanceResult(
                        question=question,
                        evaluated_chunks=len(retrieved),
                        valid_ratings_count=len(chunk_ratings),
                        sum_ratings=q_sum,
                        max_possible_ratings=q_max,
                        relevance_score_pct=q_pct,
                        status="evaluated",
                        error_message=None,
                        chunk_ratings=chunk_ratings,
                    )
                )

            valid_qs = [
                qr
                for qr in question_results
                if qr.status == "evaluated" and qr.sum_ratings is not None and qr.max_possible_ratings > 0
            ]
            failed_qs = [qr for qr in question_results if qr.status == "failed"]

            if not valid_qs:
                method_status = "failed"
                method_sum: Optional[int] = None
                method_max = sum(qr.max_possible_ratings for qr in question_results)
                method_pct: Optional[float] = None
                weighted_score: Optional[float] = None
                method_err = next((qr.error_message for qr in question_results if qr.error_message), None)
            elif failed_qs:
                method_status = "partial"
                method_sum = None
                method_max = sum(qr.max_possible_ratings for qr in question_results)
                method_pct = None
                weighted_score = None
                method_err = (
                    f"{len(failed_qs)} of {len(question_results)} question(s) failed. "
                    "Complete score is withheld until all questions succeed for fair comparison."
                )
            else:
                method_status = "evaluated"
                method_sum = sum(qr.sum_ratings or 0 for qr in valid_qs)
                method_max = sum(qr.max_possible_ratings for qr in valid_qs)
                method_pct = round((method_sum / method_max) * 100.0, 2) if method_max > 0 else None
                weighted_score = (
                    round((rel_w * method_pct) + (str_w * quality_score), 2)
                    if method_pct is not None
                    else None
                )
                method_err = None

            method_results.append(
                MethodRelevanceResult(
                    method_name=method,
                    method_label=method_label,
                    total_chunks=total_chunks,
                    average_chunk_size=round(avg_size, 2),
                    overall_quality_score=round(quality_score, 2),
                    structural_criterion_scores=structural_criteria,
                    sum_ratings=method_sum,
                    max_possible_ratings=method_max,
                    valid_questions_count=len(valid_qs),
                    total_questions_count=len(question_results),
                    context_relevance_score_pct=method_pct,
                    weighted_selection_score=weighted_score,
                    selection_rank=None,
                    status=method_status,
                    error_message=method_err,
                    question_results=question_results,
                )
            )

    completed_qs_count = sum(m.valid_questions_count for m in method_results)
    total_method_qs_count = sum(m.total_questions_count for m in method_results)
    all_methods_complete = all(
        m.status == "evaluated" and m.context_relevance_score_pct is not None
        for m in method_results
    )

    best_selection_method = None
    best_selection_label = None
    best_selection_score = None

    if completed_qs_count == 0:
        overall_status = "failed"
        overall_avg = None
        best_method = None
        best_label = None
        best_pct = None
        warning = (
            failure_reasons[0]
            if failure_reasons
            else "Context relevance evaluation failed for all chunking methods."
        )
    elif all_methods_complete:
        overall_status = "completed"
        overall_avg = round(
            sum(m.context_relevance_score_pct or 0.0 for m in method_results) / len(method_results),
            2,
        )
        rel_winner = max(
            method_results,
            key=lambda m: (m.context_relevance_score_pct or 0.0, m.overall_quality_score),
        )
        best_method = rel_winner.method_name
        best_label = rel_winner.method_label
        best_pct = rel_winner.context_relevance_score_pct

        ranked_by_selection = sorted(
            method_results,
            key=lambda m: (
                -(m.weighted_selection_score or 0.0),
                -(m.overall_quality_score or 0.0),
                m.method_name,
            ),
        )
        rank_map = {m.method_name: idx for idx, m in enumerate(ranked_by_selection, start=1)}
        method_results = [
            m.model_copy(update={"selection_rank": rank_map.get(m.method_name)})
            for m in method_results
        ]
        sel_winner = ranked_by_selection[0]
        best_selection_method = sel_winner.method_name
        best_selection_label = sel_winner.method_label
        best_selection_score = sel_winner.weighted_selection_score
        warning = None
    else:
        overall_status = "partial"
        overall_avg = None
        best_method = None
        best_label = None
        best_pct = None
        failed_methods_count = sum(1 for m in method_results if m.status != "evaluated")
        warning = (
            f"Partial evaluation ({completed_qs_count}/{total_method_qs_count} method-questions completed; "
            f"{failed_methods_count} method(s) incomplete). Comparative winner and average are withheld "
            "until all 8 methods complete the same question set — click 'Retry Failed Questions' to finish."
        )

    duration_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
    methodology_note = (
        FAST_LOCAL_METHODOLOGY_NOTE
        if evaluation_mode == "fast_local"
        else "Blind 0-5 Gemini passage relevance evaluation. Measures retrieval evidence relevance only, not final LLM answer accuracy."
    )

    response = DocumentRelevanceEvaluationResponse(
        document_id=document_id,
        document_name=classified.document_name,
        evaluated_at=datetime.now(timezone.utc),
        top_k=top_k,
        questions=questions,
        evaluation_mode=evaluation_mode,
        evaluation_duration_ms=duration_ms,
        relevance_weight=rel_w,
        structural_weight=str_w,
        overall_average_relevance_pct=overall_avg,
        best_method_by_relevance=best_method,
        best_method_label=best_label,
        best_relevance_score_pct=best_pct,
        best_method_by_selection=best_selection_method,
        best_selection_method_label=best_selection_label,
        best_selection_score=best_selection_score,
        scoring_methodology_note=methodology_note,
        status=overall_status,
        warning=warning,
        cache_source="newly_evaluated",
        is_stale=False,
        stale_reason=None,
        evaluation_fingerprint=ctx["evaluation_fingerprint"],
        document_content_hash=ctx["document_content_hash"],
        chunking_config_hash=ctx["chunking_config_hash"],
        embedding_model=ctx["embedding_model"],
        methodology_version=RELEVANCE_METHODOLOGY_VERSION,
        question_set_version=QUESTION_SET_VERSION,
        completed_questions_count=completed_qs_count,
        total_method_questions_count=total_method_qs_count,
        methods=method_results,
    )

    prev_was_completed = existing_saved is not None and existing_saved.status == "completed"
    if overall_status == "completed":
        _save_relevance_evaluation(settings, response)
    elif overall_status == "partial":
        if not prev_was_completed or retry_failed_only:
            _save_relevance_evaluation(settings, response)
        else:
            response = response.model_copy(
                update={
                    "warning": (
                        f"{warning} Previously saved complete evaluation results remain preserved in storage."
                    )
                }
            )
    elif overall_status == "failed" and prev_was_completed:
        response = response.model_copy(
            update={
                "warning": (
                    f"{warning} Previously saved complete evaluation results remain preserved in storage."
                )
            }
        )

    return response
