import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from app.chunking.pipeline import chunk_document
from app.chunking.stats import METHOD_LABELS
from app.chunking.storage import (
    get_document_chunk_dir,
    load_chunk_summary,
    load_document_chunks,
)
from app.classification.classifier import classify_document
from app.classification.storage import load_classified_document
from app.core.config import Settings
from app.db.database import upsert_relevance_evaluation
from app.embeddings.embedder import embed_texts
from app.embeddings.pipeline import _build_metadata_items, get_document_vector_dir
from app.schemas.chunking import ALL_CHUNKING_METHODS
from app.schemas.classification import ClassifiedDocumentResponse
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
from app.vectorstore.faiss_store import build_and_save_faiss_index

logger = logging.getLogger(__name__)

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

_BLIND_EVALUATOR_SYSTEM_INSTRUCTION = """You are a strict, objective retrieval relevance evaluator for a Retrieval-Augmented Generation (RAG) system.

Your task is to judge how relevant each retrieved document passage is to answering a user question.
You do not know and must not assume which retrieval or chunking method produced any passage.

Evaluate each numbered passage independently using this exact 0-5 relevance scale:
- 5: Directly and completely answers the question.
- 4: Highly relevant and contains most required information.
- 3: Partially relevant and contains useful information.
- 2: Slightly relevant with limited useful context.
- 1: Mostly unrelated.
- 0: Completely irrelevant.

Rules:
1. Judge only whether the passage contains information relevant to answering the question (not writing style or polish).
2. Return ONLY valid JSON with no markdown commentary.
3. Follow this exact JSON schema:
{
  "ratings": [
    {
      "chunk_index": 1,
      "rating": 4,
      "rationale": "One short sentence explaining why this passage earned this score."
    }
  ]
}
4. Include exactly one entry in "ratings" for every [Chunk N] provided in the prompt, with integer "rating" from 0 to 5."""


def get_relevance_evaluation_file(chunk_outputs_root: Path, document_id: str) -> Path:
    """Return path to the cached context relevance evaluation JSON for a document."""
    return get_document_chunk_dir(chunk_outputs_root, document_id) / "relevance_evaluation.json"


def load_cached_relevance_evaluation(
    chunk_outputs_root: Path,
    document_id: str,
) -> Optional[DocumentRelevanceEvaluationResponse]:
    """Load cached context relevance evaluation if present on disk."""
    rel_file = get_relevance_evaluation_file(chunk_outputs_root, document_id)
    if not rel_file.is_file():
        return None
    raw = json.loads(rel_file.read_text(encoding="utf-8"))
    return DocumentRelevanceEvaluationResponse.model_validate(raw)


def _load_or_classify_document(document_id: str, settings: Settings) -> ClassifiedDocumentResponse:
    try:
        return load_classified_document(settings.extracted_storage_path, document_id)
    except FileNotFoundError:
        return classify_document(document_id=document_id, settings=settings)


def build_representative_questions(
    document_id: str,
    settings: Settings,
    max_questions: int = 3,
) -> List[str]:
    """Deterministically derive representative evaluation questions from document content."""
    classified = _load_or_classify_document(document_id, settings)
    doc_label = classified.document_name or document_id
    questions: List[str] = []
    seen_lower: set[str] = set()

    def _add_question(candidate: str) -> None:
        cleaned = re.sub(r"\s+", " ", candidate).strip()
        if not cleaned:
            return
        key = cleaned.lower()
        if key not in seen_lower and len(questions) < max_questions:
            seen_lower.add(key)
            questions.append(cleaned)

    # 1. Grounded in substantive section headings
    heading_chars: Dict[str, int] = {}
    heading_order: List[str] = []
    for item in classified.text:
        if item.is_boilerplate or not item.section_heading:
            continue
        heading = re.sub(r"\s+", " ", item.section_heading).strip()
        if len(heading) < 4 or heading.lower() in _GENERIC_HEADINGS:
            continue
        if heading not in heading_chars:
            heading_order.append(heading)
            heading_chars[heading] = 0
        heading_chars[heading] += len(item.text or "")

    for heading in heading_order:
        if heading_chars.get(heading, 0) >= 30:
            _add_question(f"What does the section '{heading}' explain in {doc_label}?")
        if len(questions) >= max_questions:
            return questions

    # 1b. Grounded in short heading-like text blocks if section_heading metadata wasn't attached
    clean_text_items = [it for it in classified.text if not it.is_boilerplate and (it.text or "").strip()]
    for idx, item in enumerate(clean_text_items):
        candidate_line = re.sub(r"\s+", " ", item.text).strip()
        if (
            len(candidate_line) <= 90
            and not candidate_line.endswith(".")
            and len(candidate_line.split()) >= 2
            and candidate_line.lower() not in _GENERIC_HEADINGS
            and idx + 1 < len(clean_text_items)
            and len(clean_text_items[idx + 1].text.strip()) >= 40
        ):
            _add_question(f"What does '{candidate_line}' cover in {doc_label}?")
        if len(questions) >= max_questions:
            return questions

    # 2. Grounded in extracted tables
    for table in classified.tables:
        label = (table.caption or "").strip()
        if not label and table.table_number:
            label = f"Table {table.table_number}"
        if not label and table.headers:
            header_preview = ", ".join(h.strip() for h in table.headers[:3] if h.strip())
            if header_preview:
                label = f"the table covering {header_preview}"
        if label:
            _add_question(f"What key data or requirements are presented in {label}?")
        if len(questions) >= max_questions:
            return questions

    # 3. Grounded in non-decorative figures / diagrams
    for image in classified.images:
        if image.is_decorative:
            continue
        label = (image.caption or image.exhibit_label or "").strip()
        if label:
            _add_question(f"What does the figure '{label}' illustrate or describe?")
        if len(questions) >= max_questions:
            return questions

    # 4. General document-grounded fallback questions
    fallbacks = [
        f"What is the main purpose and scope of {doc_label}?",
        f"What key procedures, equipment, or methods are described in {doc_label}?",
        f"What important technical requirements or findings are highlighted in {doc_label}?",
    ]
    for fb in fallbacks:
        _add_question(fb)
        if len(questions) >= max_questions:
            break

    return questions


def _ensure_all_eight_method_indexes(document_id: str, settings: Settings) -> None:
    """Build FAISS indexes for any of the 8 chunking methods not yet indexed on disk.

    Leaves Phase E `active_text/`, `active_text_backup/`, `tables/`, `images/`, and
    `summary.json` untouched while ensuring all 8 method stores can be queried directly
    via `search_document`.
    """
    doc_vector_dir = get_document_vector_dir(settings.vector_store_path, document_id)
    missing_methods = [
        method
        for method in ALL_CHUNKING_METHODS
        if not (
            (doc_vector_dir / method / "index.faiss").is_file()
            and (doc_vector_dir / method / "metadata.json").is_file()
        )
    ]
    if not missing_methods:
        return

    try:
        chunk_data = load_document_chunks(settings.chunk_outputs_path, document_id)
    except FileNotFoundError:
        chunk_data = chunk_document(document_id=document_id, settings=settings)

    model_name = settings.embedding_model_name
    effective_batch = settings.embedding_batch_size

    for method in missing_methods:
        raw_chunks = chunk_data.text_chunks.get(method, [])
        valid_pairs = [(c, c.content.strip()) for c in raw_chunks if c.content and c.content.strip()]
        valid_chunks = [p[0] for p in valid_pairs]
        texts = [p[1] for p in valid_pairs]

        vectors, dim = embed_texts(
            texts=texts,
            model_name=model_name,
            batch_size=effective_batch,
            normalize=True,
        )
        seen_ids: set[str] = set()
        meta_items = _build_metadata_items(
            chunks=valid_chunks,
            texts=texts,
            content_type="text",
            chunking_method=method,
            model_name=model_name,
            dimension=dim,
            seen_ids=seen_ids,
        )
        build_and_save_faiss_index(vectors, meta_items, doc_vector_dir / method)


def _build_blind_relevance_prompt(
    question: str,
    chunks: List[SemanticSearchResult],
) -> str:
    """Format an anonymized evaluation prompt with zero chunking-method identifiers."""
    lines = [
        f"Question: {question}",
        "",
        "Retrieved Passages (anonymized):",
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
        timeout_seconds=settings.gemini_timeout_seconds,
        fallback_models=settings.gemini_fallback_model_list,
    )
    return _parse_blind_ratings_json(raw_json, expected_count=len(chunks))


def _save_relevance_evaluation(
    settings: Settings,
    evaluation: DocumentRelevanceEvaluationResponse,
) -> None:
    rel_file = get_relevance_evaluation_file(settings.chunk_outputs_path, evaluation.document_id)
    rel_file.parent.mkdir(parents=True, exist_ok=True)
    rel_file.write_text(evaluation.model_dump_json(indent=2), encoding="utf-8")
    try:
        upsert_relevance_evaluation(settings.sqlite_db_file, evaluation)
    except Exception as exc:
        logger.warning(
            "Could not persist relevance evaluation in SQLite for '%s': %s",
            evaluation.document_id,
            exc,
        )


def get_relevance_evaluation_status(
    document_id: str,
    settings: Settings,
) -> DocumentRelevanceEvaluationResponse:
    """Return cached context relevance evaluation, or an unevaluated state with default questions."""
    classified = _load_or_classify_document(document_id, settings)
    cached = load_cached_relevance_evaluation(settings.chunk_outputs_path, document_id)
    if cached is not None:
        return cached

    default_questions = build_representative_questions(document_id, settings, max_questions=3)
    return DocumentRelevanceEvaluationResponse(
        document_id=document_id,
        document_name=classified.document_name,
        evaluated_at=None,
        top_k=3,
        questions=default_questions,
        overall_average_relevance_pct=None,
        best_method_by_relevance=None,
        best_method_label=None,
        best_relevance_score_pct=None,
        status="not_evaluated",
        warning=None,
        methods=[],
    )


def evaluate_chunking_relevance(
    document_id: str,
    settings: Settings,
    request: Optional[RelevanceEvaluationRequest] = None,
) -> DocumentRelevanceEvaluationResponse:
    """Evaluate Context Relevance Score (%) across all 8 chunking methods using blind Gemini judging."""
    classified = _load_or_classify_document(document_id, settings)
    top_k = request.top_k if request is not None else 3
    refresh = request.refresh if request is not None else False

    if request is not None and request.questions is not None:
        questions = [
            re.sub(r"\s+", " ", q).strip()
            for q in request.questions
            if isinstance(q, str) and q.strip()
        ]
        if not questions:
            raise ValueError("Provide at least one non-empty evaluation question.")
    else:
        questions = build_representative_questions(document_id, settings, max_questions=3)

    if not refresh:
        cached = load_cached_relevance_evaluation(settings.chunk_outputs_path, document_id)
        if (
            cached is not None
            and cached.status == "completed"
            and cached.top_k == top_k
            and cached.questions == questions
        ):
            return cached

    try:
        chunk_summary = load_chunk_summary(settings.chunk_outputs_path, document_id)
    except FileNotFoundError:
        chunk_document(document_id=document_id, settings=settings)
        chunk_summary = load_chunk_summary(settings.chunk_outputs_path, document_id)

    structural_eval = evaluate_document_chunking(document_id=document_id, settings=settings)
    structural_by_method = {m.method_name: m for m in structural_eval.methods}
    stats_by_method = {ms.method: ms for ms in chunk_summary.method_stats}

    _ensure_all_eight_method_indexes(document_id, settings)

    method_results: List[MethodRelevanceResult] = []
    config_error_message: Optional[str] = None
    failure_reasons: List[str] = []

    for method in ALL_CHUNKING_METHODS:
        m_stats = stats_by_method.get(method)
        m_struct = structural_by_method.get(method)
        total_chunks = m_stats.chunk_count if m_stats else (m_struct.total_chunks if m_struct else 0)
        avg_size = float(m_stats.avg_chunk_length) if m_stats else (
            float(m_struct.average_chunk_size) if m_struct else 0.0
        )
        quality_score = float(m_struct.overall_quality_score) if m_struct else 0.0
        method_label = METHOD_LABELS.get(method, method)

        question_results: List[QuestionRelevanceResult] = []
        for question in questions:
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
                        chunk_ratings=[
                            ChunkRelevanceRating(
                                rank=idx,
                                chunk_id=item.chunk_id,
                                page=item.page,
                                similarity_score=round(float(item.score), 4),
                                relevance_rating=None,
                                rationale=None,
                            )
                            for idx, item in enumerate(retrieved, start=1)
                        ],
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
                        chunk_ratings=[
                            ChunkRelevanceRating(
                                rank=idx,
                                chunk_id=item.chunk_id,
                                page=item.page,
                                similarity_score=round(float(item.score), 4),
                                relevance_rating=None,
                                rationale=None,
                            )
                            for idx, item in enumerate(retrieved, start=1)
                        ],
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
                        chunk_ratings=[
                            ChunkRelevanceRating(
                                rank=idx,
                                chunk_id=item.chunk_id,
                                page=item.page,
                                similarity_score=round(float(item.score), 4),
                                relevance_rating=None,
                                rationale=None,
                            )
                            for idx, item in enumerate(retrieved, start=1)
                        ],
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
            method_err = next((qr.error_message for qr in question_results if qr.error_message), None)
        else:
            method_sum = sum(qr.sum_ratings or 0 for qr in valid_qs)
            method_max = sum(qr.max_possible_ratings for qr in valid_qs)
            method_pct = round((method_sum / method_max) * 100.0, 2) if method_max > 0 else None
            if failed_qs or len(valid_qs) < len(question_results):
                method_status = "partial"
                method_err = (
                    f"{len(failed_qs)} of {len(question_results)} evaluation question(s) failed "
                    "and were excluded from the relevance score instead of being counted as zero."
                )
            else:
                method_status = "evaluated"
                method_err = None

        method_results.append(
            MethodRelevanceResult(
                method_name=method,
                method_label=method_label,
                total_chunks=total_chunks,
                average_chunk_size=round(avg_size, 2),
                overall_quality_score=round(quality_score, 2),
                sum_ratings=method_sum,
                max_possible_ratings=method_max,
                valid_questions_count=len(valid_qs),
                total_questions_count=len(question_results),
                context_relevance_score_pct=method_pct,
                status=method_status,
                error_message=method_err,
                question_results=question_results,
            )
        )

    scored_methods = [m for m in method_results if m.context_relevance_score_pct is not None]
    if not scored_methods:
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
    else:
        overall_avg = round(
            sum(m.context_relevance_score_pct or 0.0 for m in scored_methods) / len(scored_methods),
            2,
        )
        winner = max(
            scored_methods,
            key=lambda m: (m.context_relevance_score_pct or 0.0, m.overall_quality_score),
        )
        best_method = winner.method_name
        best_label = winner.method_label
        best_pct = winner.context_relevance_score_pct

        if all(m.status == "evaluated" for m in method_results):
            overall_status = "completed"
            warning = None
        else:
            overall_status = "partial"
            failed_or_partial = sum(1 for m in method_results if m.status != "evaluated")
            warning = (
                f"{failed_or_partial} chunking method(s) had partial or failed evaluations; "
                "failed questions were excluded rather than scored as zero."
            )

    response = DocumentRelevanceEvaluationResponse(
        document_id=document_id,
        document_name=classified.document_name,
        evaluated_at=datetime.now(timezone.utc),
        top_k=top_k,
        questions=questions,
        overall_average_relevance_pct=overall_avg,
        best_method_by_relevance=best_method,
        best_method_label=best_label,
        best_relevance_score_pct=best_pct,
        status=overall_status,
        warning=warning,
        methods=method_results,
    )

    if overall_status in {"completed", "partial"}:
        _save_relevance_evaluation(settings, response)

    return response
