import hashlib
import json
import logging
import math
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from app.chunking.pipeline import chunk_document
from app.chunking.stats import METHOD_LABELS
from app.chunking.storage import get_document_chunk_dir, load_document_chunks
from app.chunking.text_chunkers import split_sentences
from app.classification.classifier import classify_document
from app.classification.storage import load_classified_document
from app.core.config import Settings
from app.schemas.chunking import (
    ALL_CHUNKING_METHODS,
    ChunkItem,
    ChunkingParameters,
    DocumentChunkingResponse,
)
from app.schemas.classification import ClassifiedDocumentResponse, ClassifiedTextItem
from app.schemas.evaluation import (
    ChunkingRecommendation,
    CriterionScore,
    DocumentChunkingEvaluationResponse,
    EvaluationWeights,
    MethodEvaluationResult,
)

logger = logging.getLogger(__name__)

_CRITERION_META: Dict[str, Tuple[str, str]] = {
    "sentence_integrity": ("Sentence Integrity", "measurable"),
    "paragraph_integrity": ("Paragraph Integrity", "measurable"),
    "semantic_coherence": ("Semantic Coherence", "heuristic"),
    "context_preservation": ("Context Preservation", "heuristic"),
    "chunk_size_consistency": ("Chunk Size Consistency", "measurable"),
    "content_coverage": ("Content Coverage", "measurable"),
    "duplication_control": ("Duplication Control", "measurable"),
}

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "being", "by", "for",
    "from", "has", "have", "he", "in", "is", "it", "its", "may", "of", "on",
    "or", "that", "the", "their", "them", "there", "these", "they", "this",
    "to", "was", "were", "which", "who", "will", "with", "would", "can", "not",
    "such", "other", "also", "if", "when", "where", "than", "into", "more",
}

_TERMINAL_PUNCT_RE = re.compile(r"(?:[.!?:…][\"'”’\)\]]*\d{0,2}|[.!?:…]\s*)$")
_HEADING_LIKE_RE = re.compile(
    r"^(?:[A-Z0-9][A-Za-z0-9\s,&/\-–:()]{1,90}|#{1,6}\s+.+)$"
)

_CLOSE_TIE_MARGIN = 2.5
_MIN_EVALUABLE_TEXT_CHARS = 40


def _norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def _alnum_words(text: str) -> List[str]:
    return re.findall(r"[a-z0-9]+", (text or "").lower())


def _is_heading_only_chunk(chunk: ChunkItem) -> bool:
    stripped = (chunk.content or "").strip()
    if not stripped:
        return False
    words = stripped.split()
    if len(words) > 12 or len(stripped) > 100:
        return False
    if stripped.endswith(".") or stripped.endswith("!") or stripped.endswith("?"):
        return False
    heading = str(chunk.metadata.get("section_heading") or "").strip()
    if heading and _norm_ws(stripped).lower() == _norm_ws(heading).lower():
        return True
    return len(words) <= 8 and bool(_HEADING_LIKE_RE.match(stripped))


def _configured_upper_bound(method: str, params: ChunkingParameters) -> int:
    mapping = {
        "fixed_size": params.fixed_chunk_size,
        "token_based": max(600, params.token_max_tokens * 8),
        "sentence_based": params.sentence_max_chars,
        "paragraph_based": params.paragraph_max_chars,
        "recursive": params.recursive_chunk_size,
        "sliding_window": params.sliding_window_size,
        "semantic": params.semantic_max_chars,
        "structure_section": params.section_max_chars,
    }
    return mapping.get(method, 1000)


def _intentional_overlap_rate(method: str, params: ChunkingParameters) -> float:
    if method == "sliding_window":
        return max(
            0.0,
            (params.sliding_window_size - params.sliding_step_size) / max(1, params.sliding_window_size),
        )
    if method == "fixed_size":
        return params.fixed_overlap / max(1, params.fixed_chunk_size)
    if method == "token_based":
        return params.token_overlap / max(1, params.token_max_tokens)
    if method == "sentence_based":
        return min(0.35, params.sentence_overlap / max(1, params.sentence_max_sentences))
    if method == "recursive":
        return params.recursive_overlap / max(1, params.recursive_chunk_size)
    if method == "structure_section":
        return params.section_overlap_chars / max(1, params.section_max_chars)
    return 0.0


def compute_chunks_fingerprint(
    chunk_dir: Path,
    weights: EvaluationWeights,
) -> str:
    """Compute a deterministic hash covering current chunk files, parameters, and weights."""
    hasher = hashlib.sha256()
    summary_file = chunk_dir / "summary.json"
    if summary_file.is_file():
        hasher.update(summary_file.read_bytes())

    methods_dir = chunk_dir / "methods"
    for method in ALL_CHUNKING_METHODS:
        hasher.update(method.encode("utf-8"))
        m_file = methods_dir / f"{method}.json"
        if m_file.is_file():
            hasher.update(m_file.read_bytes())

    hasher.update(json.dumps(weights.model_dump(mode="json"), sort_keys=True).encode("utf-8"))
    return hasher.hexdigest()


def _build_idf_map(clean_items: List[ClassifiedTextItem]) -> Dict[str, float]:
    sentences: List[str] = []
    for item in clean_items:
        sentences.extend(split_sentences(item.text))
    if not sentences:
        return {}

    doc_freq: Counter[str] = Counter()
    for sent in sentences:
        toks = {w for w in _alnum_words(sent) if len(w) > 1 and w not in _STOPWORDS}
        for tok in toks:
            doc_freq[tok] += 1

    num_docs = len(sentences)
    return {tok: math.log((1.0 + num_docs) / (1.0 + df)) + 1.0 for tok, df in doc_freq.items()}


def _tfidf_cosine(sent_a: str, sent_b: str, idf: Dict[str, float]) -> float:
    toks_a = [w for w in _alnum_words(sent_a) if len(w) > 1 and w not in _STOPWORDS]
    toks_b = [w for w in _alnum_words(sent_b) if len(w) > 1 and w not in _STOPWORDS]
    if not toks_a or not toks_b:
        return 0.0

    cnt_a = Counter(toks_a)
    cnt_b = Counter(toks_b)
    len_a = len(toks_a)
    len_b = len(toks_b)

    vec_a = {t: (c / len_a) * idf.get(t, 1.0) for t, c in cnt_a.items()}
    vec_b = {t: (c / len_b) * idf.get(t, 1.0) for t, c in cnt_b.items()}

    dot = sum(val * vec_b.get(tok, 0.0) for tok, val in vec_a.items())
    norm_a = math.sqrt(sum(v * v for v in vec_a.values()))
    norm_b = math.sqrt(sum(v * v for v in vec_b.values()))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def _extract_reference_units(
    clean_items: List[ClassifiedTextItem],
) -> Tuple[List[str], List[str], List[str], List[Tuple[str, str, str]], set[str], set[int]]:
    """Build normalized sentences, paragraphs, tokens, 3-word shingles, and page coverage baseline."""
    raw_sentences: List[str] = []
    raw_paragraphs: List[str] = []
    all_words: List[str] = []
    shingles: List[Tuple[str, str, str]] = []
    clean_pages: set[int] = set()

    for item in clean_items:
        clean_pages.add(item.page)
        text = item.text.strip()
        if not text:
            continue

        # Sentences
        for sent in split_sentences(text):
            cleaned_s = _norm_ws(sent)
            if len(cleaned_s) >= 20 and len(cleaned_s.split()) >= 3:
                raw_sentences.append(cleaned_s)

        # Paragraphs
        blocks = [p.strip() for p in re.split(r"\n\s*\n+", text) if p.strip()]
        for blk in blocks:
            if len(_norm_ws(blk)) >= 40:
                raw_paragraphs.append(_norm_ws(blk))

        words = _alnum_words(text)
        all_words.extend(w for w in words if len(w) >= 2)
        if len(words) >= 3:
            for idx in range(len(words) - 2):
                shingles.append((words[idx], words[idx + 1], words[idx + 2]))

    if not raw_sentences:
        for item in clean_items:
            for sent in split_sentences(item.text):
                cleaned_s = _norm_ws(sent)
                if len(cleaned_s) >= 8:
                    raw_sentences.append(cleaned_s)

    if not raw_paragraphs:
        for item in clean_items:
            cleaned_p = _norm_ws(item.text)
            if len(cleaned_p) >= 25:
                raw_paragraphs.append(cleaned_p)

    # Deduplicate shingles into set for fast deterministic recall checks
    unique_shingles = list(dict.fromkeys(shingles))
    # Limit to representative sample if huge (> 4000) deterministically via stride=1..k
    if len(unique_shingles) > 4000:
        stride = max(1, len(unique_shingles) // 4000)
        unique_shingles = unique_shingles[::stride]

    return (
        raw_sentences,
        raw_paragraphs,
        all_words,
        unique_shingles,
        {w for w in all_words if len(w) >= 2},
        clean_pages,
    )


def _evaluate_single_method(
    document_id: str,
    method: str,
    chunks: List[ChunkItem],
    clean_items: List[ClassifiedTextItem],
    params: ChunkingParameters,
    weights: EvaluationWeights,
    idf_map: Dict[str, float],
    ref_sentences: List[str],
    ref_paragraphs: List[str],
    ref_shingles: List[Tuple[str, str, str]],
    ref_vocab: set[str],
    clean_pages: set[int],
) -> MethodEvaluationResult:
    method_label = METHOD_LABELS.get(method, method)
    norm_weights = weights.normalized_dict()
    total_chunks = len(chunks)

    if not clean_items or sum(len(_norm_ws(i.text)) for i in clean_items) < _MIN_EVALUABLE_TEXT_CHARS:
        criteria = {
            k: CriterionScore(
                name=k,
                label=label,
                score=None,
                weight=round(norm_weights[k], 4),
                effective_weight=0.0,
                weighted_contribution=0.0,
                metric_type=mtype,  # type: ignore[arg-type]
                available=False,
                details="Unavailable because the document has insufficient non-boilerplate text.",
            )
            for k, (label, mtype) in _CRITERION_META.items()
        }
        return MethodEvaluationResult(
            document_id=document_id,
            method_name=method,
            method_label=method_label,
            overall_quality_score=0.0,
            individual_criterion_scores=criteria,
            total_chunks=total_chunks,
            average_chunk_size=round(sum(len(c.content) for c in chunks) / total_chunks, 2) if chunks else 0.0,
            minimum_chunk_size=min((len(c.content) for c in chunks), default=0),
            maximum_chunk_size=max((len(c.content) for c in chunks), default=0),
            sentence_boundary_violations=0,
            paragraph_boundary_violations=0,
            duplication_rate=0.0,
            intentional_overlap_rate=round(_intentional_overlap_rate(method, params), 4),
            content_coverage=0.0,
            unavailable_criteria=list(_CRITERION_META.keys()),
            evaluation_explanation="Insufficient non-boilerplate text available in document to evaluate chunking quality reliably.",
            strengths=[],
            limitations=["Insufficient document text for reliable quality scoring."],
        )

    if total_chunks == 0:
        criteria = {
            k: CriterionScore(
                name=k,
                label=label,
                score=0.0,
                weight=round(norm_weights[k], 4),
                effective_weight=round(norm_weights[k], 4),
                weighted_contribution=0.0,
                metric_type=mtype,  # type: ignore[arg-type]
                available=True,
                details="0 chunks were produced by this method for non-empty document text.",
            )
            for k, (label, mtype) in _CRITERION_META.items()
        }
        return MethodEvaluationResult(
            document_id=document_id,
            method_name=method,
            method_label=method_label,
            overall_quality_score=0.0,
            individual_criterion_scores=criteria,
            total_chunks=0,
            average_chunk_size=0.0,
            minimum_chunk_size=0,
            maximum_chunk_size=0,
            sentence_boundary_violations=len(ref_sentences),
            paragraph_boundary_violations=len(ref_paragraphs),
            duplication_rate=0.0,
            intentional_overlap_rate=round(_intentional_overlap_rate(method, params), 4),
            content_coverage=0.0,
            unavailable_criteria=[],
            evaluation_explanation=f"{method_label} produced 0 chunks despite extracted clean text.",
            strengths=[],
            limitations=["Generated zero chunks."],
        )

    item_heading_by_id: Dict[str, str] = {
        item.content_id: (item.section_heading or "").strip()
        for item in clean_items
        if (item.section_heading or "").strip()
    }

    lengths = [len(c.content) for c in chunks]
    avg_len = round(sum(lengths) / total_chunks, 2)
    min_len = min(lengths)
    max_len = max(lengths)

    chunk_alnum_joined = [" ".join(_alnum_words(c.content)) for c in chunks]
    chunk_word_lists = [_alnum_words(c.content) for c in chunks]

    # ------------------------------------------------------------------
    # A. Sentence Integrity
    # ------------------------------------------------------------------
    body_chunks = [c for c in chunks if not _is_heading_only_chunk(c)]
    boundary_edge_cuts = 0
    truncated_chunks = 0

    for c in body_chunks:
        stripped = (c.content or "").strip()
        if not stripped:
            continue
        first_ch = stripped[0]
        starts_broken = first_ch.islower() or first_ch in (",", ";", ")", "]", ".")
        ends_broken = not bool(_TERMINAL_PUNCT_RE.search(stripped))
        if starts_broken:
            boundary_edge_cuts += 1
        if ends_broken:
            boundary_edge_cuts += 1
        if starts_broken or ends_broken:
            truncated_chunks += 1

    if ref_sentences:
        unpreserved_sentences = 0
        for sent in ref_sentences:
            sent_key = " ".join(_alnum_words(sent))
            if not sent_key:
                continue
            if not any(sent_key in ck for ck in chunk_alnum_joined):
                unpreserved_sentences += 1

        edge_denominator = max(1, 2 * len(body_chunks)) if body_chunks else 1
        edge_score = max(0.0, 1.0 - (boundary_edge_cuts / edge_denominator))
        sent_recall = max(0.0, 1.0 - (unpreserved_sentences / len(ref_sentences)))
        sentence_score = round(100.0 * (0.55 * edge_score + 0.45 * sent_recall), 2)
        sent_avail = True
        sent_details = (
            f"{boundary_edge_cuts} broken chunk start/end boundary edges across {len(body_chunks)} body chunks; "
            f"{len(ref_sentences) - unpreserved_sentences}/{len(ref_sentences)} reference sentences preserved intact."
        )
        sentence_violations = boundary_edge_cuts
    else:
        sentence_score = None
        sent_avail = False
        sentence_violations = boundary_edge_cuts
        sent_details = "Unavailable: no substantive multi-word reference sentences found."

    # ------------------------------------------------------------------
    # B. Paragraph Integrity
    # ------------------------------------------------------------------
    paragraph_violations = 0
    if ref_paragraphs:
        for para in ref_paragraphs:
            para_key = " ".join(_alnum_words(para))
            if not para_key:
                continue
            if not any(para_key in ck for ck in chunk_alnum_joined):
                paragraph_violations += 1
        para_score = round(100.0 * max(0.0, 1.0 - (paragraph_violations / len(ref_paragraphs))), 2)
        para_avail = True
        para_details = (
            f"{len(ref_paragraphs) - paragraph_violations}/{len(ref_paragraphs)} reference paragraphs preserved "
            f"without mid-paragraph fragmentation ({paragraph_violations} boundary violations)."
        )
    else:
        para_score = None
        para_avail = False
        para_details = "Unavailable: no multi-character reference paragraphs detected."

    # ------------------------------------------------------------------
    # C. Semantic Coherence (Heuristic)
    # ------------------------------------------------------------------
    coherence_scores_per_chunk: List[float] = []
    mixed_heading_chunks = 0
    for c in chunks:
        src_ids = c.metadata.get("source_content_ids") or []
        headings_in_chunk = {
            item_heading_by_id[cid] for cid in src_ids if cid in item_heading_by_id
        }
        if len(headings_in_chunk) > 1:
            mixed_heading_chunks += 1

        sents = [s for s in split_sentences(c.content) if len(_norm_ws(s)) >= 12]
        if len(sents) >= 2:
            sims = [
                _tfidf_cosine(sents[i], sents[i + 1], idf_map)
                for i in range(len(sents) - 1)
            ]
            mean_sim = sum(sims) / len(sims)
            # Map domain adjacent TF-IDF similarity [0.00..0.18] -> [0.55..1.00]
            mapped = min(1.0, 0.55 + (mean_sim / 0.18) * 0.45)
            coherence_scores_per_chunk.append(mapped)
        elif len(sents) == 1:
            stripped = (c.content or "").strip()
            if _is_heading_only_chunk(c):
                coherence_scores_per_chunk.append(0.75)
            elif len(stripped) >= 60 and _TERMINAL_PUNCT_RE.search(stripped):
                coherence_scores_per_chunk.append(0.72)
            else:
                coherence_scores_per_chunk.append(0.45)

    if coherence_scores_per_chunk:
        base_coh = sum(coherence_scores_per_chunk) / len(coherence_scores_per_chunk)
        mix_ratio = mixed_heading_chunks / total_chunks
        mix_penalty = min(0.28, mix_ratio * 0.45)
        coherence_score = round(100.0 * max(0.0, base_coh - mix_penalty), 2)
        coh_avail = True
        coh_details = (
            f"Heuristic intra-chunk TF-IDF sentence continuity score {base_coh:.2f}; "
            f"{mixed_heading_chunks}/{total_chunks} chunks cross distinct section headings."
        )
    else:
        coherence_score = None
        coh_avail = False
        coh_details = "Unavailable: insufficient multi-sentence units to score semantic coherence."

    # ------------------------------------------------------------------
    # D. Context Preservation (Heuristic)
    # ------------------------------------------------------------------
    substantive_chunks = 0
    heading_and_rich_chunks = 0
    micro_fragment_count = 0

    for idx_c, c in enumerate(chunks):
        words = chunk_word_lists[idx_c]
        c_len = len(c.content.strip())
        is_heading = _is_heading_only_chunk(c)
        if c_len < 100 and not is_heading:
            micro_fragment_count += 1
        elif c_len >= 120 and len(words) >= 18:
            substantive_chunks += 1
        elif is_heading:
            substantive_chunks += 0.5  # heading alone retains label but lacks body context

        has_heading = bool(str(c.metadata.get("section_heading") or "").strip())
        if has_heading and len(words) >= 15:
            heading_and_rich_chunks += 1

    substantive_ratio = min(1.0, substantive_chunks / total_chunks)
    heading_rich_ratio = heading_and_rich_chunks / total_chunks
    complete_boundary_ratio = max(0.0, 1.0 - (truncated_chunks / max(1, len(body_chunks) or total_chunks)))

    context_score = round(
        100.0 * (0.45 * substantive_ratio + 0.30 * complete_boundary_ratio + 0.25 * heading_rich_ratio),
        2,
    )
    context_details = (
        f"{micro_fragment_count} micro-fragments (<100 chars non-heading); "
        f"{heading_and_rich_chunks}/{total_chunks} chunks pair section heading with informative context."
    )

    # ------------------------------------------------------------------
    # E. Chunk Size Consistency
    # ------------------------------------------------------------------
    upper_bound = _configured_upper_bound(method, params)
    # Also avoid rewarding huge blocks > 1400 chars even if configured high
    effective_max = min(max(upper_bound, 400), 1400)
    min_healthy = 120

    in_bounds_count = sum(
        1 for ln in lengths if min_healthy <= ln <= effective_max * 1.10
    )
    in_bounds_ratio = in_bounds_count / total_chunks

    mean_chars = sum(lengths) / total_chunks
    variance = sum((ln - mean_chars) ** 2 for ln in lengths) / total_chunks
    std_dev = math.sqrt(variance)
    cv = std_dev / max(1.0, mean_chars)
    cv_factor = max(0.0, 1.0 - max(0.0, cv - 0.20) * 0.75)

    avg_overflow = sum(max(0, ln - effective_max) / effective_max for ln in lengths) / total_chunks
    overflow_penalty = min(0.50, avg_overflow * 0.65)

    size_score = round(100.0 * max(0.0, 0.55 * in_bounds_ratio + 0.45 * cv_factor - overflow_penalty), 2)
    size_details = (
        f"{in_bounds_count}/{total_chunks} chunks within [{min_healthy}, {int(effective_max * 1.1)}] chars "
        f"(avg={avg_len}, min={min_len}, max={max_len}, CV={cv:.2f})."
    )

    # ------------------------------------------------------------------
    # F. Content Coverage
    # ------------------------------------------------------------------
    chunk_shingles: set[Tuple[str, str, str]] = set()
    chunk_vocab: set[str] = set()
    covered_pages: set[int] = set()
    for idx_c, c in enumerate(chunks):
        covered_pages.add(c.page)
        pages_meta = c.metadata.get("pages")
        if isinstance(pages_meta, list):
            for p in pages_meta:
                if isinstance(p, int):
                    covered_pages.add(p)
        words = chunk_word_lists[idx_c]
        chunk_vocab.update(w for w in words if len(w) >= 2)
        if len(words) >= 3:
            for i in range(len(words) - 2):
                chunk_shingles.add((words[i], words[i + 1], words[i + 2]))

    if ref_vocab:
        vocab_recall = len(ref_vocab & chunk_vocab) / len(ref_vocab)
        shingle_recall = (
            len(set(ref_shingles) & chunk_shingles) / len(ref_shingles)
            if ref_shingles
            else vocab_recall
        )
        page_recall = len(clean_pages & covered_pages) / max(1, len(clean_pages))
        coverage_ratio = round(min(1.0, 0.50 * shingle_recall + 0.30 * vocab_recall + 0.20 * page_recall), 4)
        coverage_score = round(coverage_ratio * 100.0, 2)
        cov_avail = True
        cov_details = (
            f"Word recall {vocab_recall * 100:.1f}%, 3-word phrase recall {shingle_recall * 100:.1f}%, "
            f"page coverage {len(clean_pages & covered_pages)}/{len(clean_pages)}."
        )
    else:
        coverage_ratio = 0.0
        coverage_score = None
        cov_avail = False
        cov_details = "Unavailable: no reference tokens found in document."

    # ------------------------------------------------------------------
    # G. Duplication Control (respecting intentional overlap)
    # ------------------------------------------------------------------
    raw_doc_chars = sum(len(_norm_ws(item.text)) for item in clean_items)
    total_chunk_chars = sum(len(_norm_ws(c.content)) for c in chunks)
    dup_rate = round(max(0.0, total_chunk_chars - raw_doc_chars) / max(1, total_chunk_chars), 4)
    expected_overlap = round(_intentional_overlap_rate(method, params), 4)

    # Exact duplicate normalized chunks indicate unnecessary repetition
    norm_contents = [_norm_ws(c.content).lower() for c in chunks if len(_norm_ws(c.content)) >= 30]
    seen_norm: set[str] = set()
    exact_dup_count = 0
    for nc in norm_contents:
        if nc in seen_norm:
            exact_dup_count += 1
        else:
            seen_norm.add(nc)

    # Excess duplication strictly beyond expected method overlap (+5% tolerance for separators)
    unintended_dup = max(0.0, dup_rate - expected_overlap - 0.05)
    exact_dup_ratio = exact_dup_count / max(1, total_chunks)
    dup_score = round(100.0 * max(0.0, 1.0 - min(1.0, unintended_dup * 1.8 + exact_dup_ratio * 1.2)), 2)
    dup_details = (
        f"Measured overlap/duplication rate {dup_rate * 100:.1f}% vs expected {expected_overlap * 100:.1f}% "
        f"(unintended excess {unintended_dup * 100:.1f}%, duplicate chunks={exact_dup_count})."
    )

    # ------------------------------------------------------------------
    # Aggregate Available Criteria & Transparent Re-normalization
    # ------------------------------------------------------------------
    raw_criteria_specs = [
        ("sentence_integrity", sentence_score, sent_avail, sent_details),
        ("paragraph_integrity", para_score, para_avail, para_details),
        ("semantic_coherence", coherence_score, coh_avail, coh_details),
        ("context_preservation", context_score, True, context_details),
        ("chunk_size_consistency", size_score, True, size_details),
        ("content_coverage", coverage_score, cov_avail, cov_details),
        ("duplication_control", dup_score, True, dup_details),
    ]

    available_weight_sum = sum(
        norm_weights[name] for name, sc, avail, _ in raw_criteria_specs if avail and sc is not None
    )
    unavailable: List[str] = []
    criterion_models: Dict[str, CriterionScore] = {}
    overall_total = 0.0

    for name, sc, avail, details in raw_criteria_specs:
        label, mtype = _CRITERION_META[name]
        base_w = norm_weights[name]
        if avail and sc is not None and available_weight_sum > 0.0:
            eff_w = base_w / available_weight_sum
            contrib = sc * eff_w
            overall_total += contrib
        else:
            eff_w = 0.0
            contrib = 0.0
            unavailable.append(name)

        criterion_models[name] = CriterionScore(
            name=name,
            label=label,
            score=sc,
            weight=round(base_w, 4),
            effective_weight=round(eff_w, 4),
            weighted_contribution=round(contrib, 2),
            metric_type=mtype,  # type: ignore[arg-type]
            available=avail and sc is not None,
            details=details,
        )

    overall_score = round(min(100.0, max(0.0, overall_total)), 2)

    strengths, limitations = _summarize_strengths_and_limits(
        method=method,
        criterion_models=criterion_models,
        sentence_violations=sentence_violations,
        paragraph_violations=paragraph_violations,
        dup_rate=dup_rate,
        expected_overlap=expected_overlap,
        max_len=max_len,
        min_len=min_len,
        effective_max=effective_max,
    )

    explanation = _build_method_explanation(
        method_label=method_label,
        overall_score=overall_score,
        strengths=strengths,
        limitations=limitations,
        unavailable=unavailable,
    )

    return MethodEvaluationResult(
        document_id=document_id,
        method_name=method,
        method_label=method_label,
        overall_quality_score=overall_score,
        individual_criterion_scores=criterion_models,
        total_chunks=total_chunks,
        average_chunk_size=avg_len,
        minimum_chunk_size=min_len,
        maximum_chunk_size=max_len,
        sentence_boundary_violations=sentence_violations,
        paragraph_boundary_violations=paragraph_violations,
        duplication_rate=dup_rate,
        intentional_overlap_rate=expected_overlap,
        content_coverage=coverage_ratio,
        unavailable_criteria=unavailable,
        evaluation_explanation=explanation,
        strengths=strengths,
        limitations=limitations,
    )


def _summarize_strengths_and_limits(
    method: str,
    criterion_models: Dict[str, CriterionScore],
    sentence_violations: int,
    paragraph_violations: int,
    dup_rate: float,
    expected_overlap: float,
    max_len: int,
    min_len: int,
    effective_max: int,
) -> Tuple[List[str], List[str]]:
    strengths: List[str] = []
    limitations: List[str] = []

    sorted_avail = sorted(
        (c for c in criterion_models.values() if c.available and c.score is not None),
        key=lambda c: c.score or 0.0,
        reverse=True,
    )
    for crit in sorted_avail[:3]:
        if (crit.score or 0.0) >= 82.0:
            strengths.append(f"Strong {crit.label.lower()} ({crit.score:.1f}/100)")

    for crit in sorted_avail:
        if (crit.score or 0.0) < 68.0:
            limitations.append(f"Lower {crit.label.lower()} ({crit.score:.1f}/100)")

    if sentence_violations > 0 and "sentence_integrity" not in " ".join(limitations).lower():
        limitations.append(f"{sentence_violations} sentence boundary split(s)")
    if paragraph_violations > 0 and "paragraph_integrity" not in " ".join(limitations).lower():
        limitations.append(f"{paragraph_violations} paragraph boundary split(s)")
    if max_len > effective_max * 1.15:
        limitations.append(f"Max chunk length ({max_len} chars) exceeds target ceiling ({effective_max} chars)")
    if min_len > 0 and min_len < 60:
        limitations.append(f"Produces small tail/heading chunks down to {min_len} chars")
    if method == "sliding_window" and expected_overlap >= 0.25:
        strengths.append(
            f"Intentional window overlap ({dup_rate * 100:.1f}%) matches configured sliding step without excessive redundancy"
        )

    if not strengths and sorted_avail:
        top = sorted_avail[0]
        strengths.append(f"Highest score on {top.label.lower()} ({top.score:.1f}/100)")
    if not limitations:
        limitations.append("No major structural weaknesses detected on this document")

    return strengths[:3], limitations[:3]


def _build_method_explanation(
    method_label: str,
    overall_score: float,
    strengths: List[str],
    limitations: List[str],
    unavailable: List[str],
) -> str:
    parts = [f"{method_label} achieved {overall_score:.1f}/100."]
    if strengths:
        parts.append(f"Strengths: {'; '.join(strengths)}.")
    if limitations:
        parts.append(f"Notes: {'; '.join(limitations)}.")
    if unavailable:
        parts.append(f"Unavailable criteria re-weighted transparently: {', '.join(unavailable)}.")
    return " ".join(parts)


def _build_recommendation(
    classified: ClassifiedDocumentResponse,
    methods: List[MethodEvaluationResult],
) -> ChunkingRecommendation:
    evidence_note = (
        "Scores are deterministic heuristic Chunking Quality Scores (0–100) combining measurable metrics "
        "(sentence/paragraph boundary splits, chunk size consistency, coverage, duplication control) and "
        "heuristic assessments (TF-IDF semantic coherence and context preservation)."
    )

    clean_chars = sum(
        len(_norm_ws(i.text)) for i in classified.text if not i.is_boilerplate and i.text.strip()
    )
    evaluable = [m for m in methods if m.total_chunks > 0 and len(m.unavailable_criteria) <= 3]

    if clean_chars < _MIN_EVALUABLE_TEXT_CHARS or len(evaluable) < 2:
        return ChunkingRecommendation(
            status="insufficient_evidence",
            recommended_method=None,
            recommended_method_label=None,
            recommended_score=None,
            runner_up_method=None,
            runner_up_method_label=None,
            runner_up_score=None,
            score_margin=0.0,
            close_tie_detected=False,
            reason=(
                "Insufficient clean non-boilerplate text or comparable method outputs to reliably select a "
                "best-performing chunking method for this document."
            ),
            strengths=[],
            limitations=["Document lacks enough clean multi-sentence text for comparative evaluation."],
            evidence_note=evidence_note,
        )

    ranked = sorted(evaluable, key=lambda m: (-m.overall_quality_score, m.method_name))
    best = ranked[0]
    runner_up = ranked[1]
    margin = round(best.overall_quality_score - runner_up.overall_quality_score, 2)
    is_close = margin < _CLOSE_TIE_MARGIN

    if is_close:
        reason = (
            f"{best.method_label} scored highest at {best.overall_quality_score:.1f}/100, closely followed by "
            f"{runner_up.method_label} ({runner_up.overall_quality_score:.1f}/100). The difference between the top "
            f"two methods is small ({margin:.1f} points), so either performs comparably on '{classified.document_name}'; "
            f"{best.method_label} holds a slight edge due to {best.strengths[0].lower() if best.strengths else 'overall balance'}."
        )
        status = "close_tie"
    else:
        reason = (
            f"{best.method_label} is recommended for '{classified.document_name}' with a quality score of "
            f"{best.overall_quality_score:.1f}/100 ({margin:.1f} points ahead of {runner_up.method_label} at "
            f"{runner_up.overall_quality_score:.1f}/100), driven by "
            f"{', '.join(s.lower() for s in best.strengths[:2]) if best.strengths else 'balanced boundary and coverage metrics'}."
        )
        status = "recommended"

    return ChunkingRecommendation(
        status=status,
        recommended_method=best.method_name,
        recommended_method_label=best.method_label,
        recommended_score=best.overall_quality_score,
        runner_up_method=runner_up.method_name,
        runner_up_method_label=runner_up.method_label,
        runner_up_score=runner_up.overall_quality_score,
        score_margin=margin,
        close_tie_detected=is_close,
        reason=reason,
        strengths=best.strengths,
        limitations=best.limitations,
        evidence_note=evidence_note,
    )


def evaluate_document_chunking(
    document_id: str,
    settings: Settings,
    weights: Optional[EvaluationWeights] = None,
    force_recompute: bool = False,
) -> DocumentChunkingEvaluationResponse:
    """Evaluate all 8 chunking methods for a document and persist the comparison."""
    active_weights = weights or EvaluationWeights()
    chunk_root = settings.chunk_outputs_path
    doc_chunk_dir = get_document_chunk_dir(chunk_root, document_id)

    try:
        chunk_data: DocumentChunkingResponse = load_document_chunks(chunk_root, document_id)
    except FileNotFoundError:
        chunk_data = chunk_document(document_id=document_id, settings=settings)

    fingerprint = compute_chunks_fingerprint(doc_chunk_dir, active_weights)
    eval_file = doc_chunk_dir / "evaluation.json"

    if not force_recompute and eval_file.is_file():
        try:
            cached = DocumentChunkingEvaluationResponse.model_validate_json(
                eval_file.read_text(encoding="utf-8")
            )
            if cached.chunks_fingerprint == fingerprint:
                return cached
        except Exception as exc:
            logger.warning("Failed to read cached chunking evaluation for '%s': %s", document_id, exc)

    extracted_root = settings.extracted_storage_path
    try:
        classified = load_classified_document(extracted_root, document_id)
    except FileNotFoundError:
        classified = classify_document(document_id=document_id, settings=settings)

    clean_items = [
        item for item in classified.text if not item.is_boilerplate and item.text.strip()
    ]
    idf_map = _build_idf_map(clean_items)
    (
        ref_sentences,
        ref_paragraphs,
        _all_words,
        ref_shingles,
        ref_vocab,
        clean_pages,
    ) = _extract_reference_units(clean_items)

    results: List[MethodEvaluationResult] = []
    for method in ALL_CHUNKING_METHODS:
        method_chunks = chunk_data.text_chunks.get(method, [])
        res = _evaluate_single_method(
            document_id=document_id,
            method=method,
            chunks=method_chunks,
            clean_items=clean_items,
            params=chunk_data.parameters,
            weights=active_weights,
            idf_map=idf_map,
            ref_sentences=ref_sentences,
            ref_paragraphs=ref_paragraphs,
            ref_shingles=ref_shingles,
            ref_vocab=ref_vocab,
            clean_pages=clean_pages,
        )
        results.append(res)

    results.sort(key=lambda m: (-m.overall_quality_score, m.method_name))
    recommendation = _build_recommendation(classified, results)

    response = DocumentChunkingEvaluationResponse(
        document_id=chunk_data.document_id,
        document_name=chunk_data.document_name,
        total_pages=chunk_data.total_pages,
        evaluated_at=datetime.now(timezone.utc),
        chunks_fingerprint=fingerprint,
        weights=active_weights,
        recommendation=recommendation,
        methods=results,
    )

    doc_chunk_dir.mkdir(parents=True, exist_ok=True)
    eval_file.write_text(response.model_dump_json(indent=2), encoding="utf-8")
    try:
        from app.db.database import upsert_chunking_evaluation

        upsert_chunking_evaluation(settings.sqlite_db_file, response)
    except Exception as exc:
        logger.warning("SQLite evaluation sync skipped for '%s': %s", document_id, exc)
    logger.info(
        "Phase D chunking evaluation completed for '%s': recommended='%s' (score=%s)",
        document_id,
        recommendation.recommended_method,
        recommendation.recommended_score,
    )
    return response
