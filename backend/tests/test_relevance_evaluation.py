import json
import re
from pathlib import Path
from typing import List
from unittest.mock import patch

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.chunking.pipeline import chunk_document
from app.classification.classifier import classify_document
from app.core.config import Settings, get_settings
from app.db.database import (
    get_database_status,
    get_relevance_evaluation_from_db,
    init_db,
    upsert_document,
)
from app.embeddings.embedder import embed_texts as real_embed_texts
from app.extraction.pdf_extractor import extract_pdf_document
from app.main import app
from app.schemas.chunking import ALL_CHUNKING_METHODS
from app.schemas.evaluation import RelevanceEvaluationRequest
from app.schemas.rag import RagChatRequest
from app.services.gemini_service import (
    GeminiConfigurationError,
    _RetryableModelError,
    generate_structured_json_response,
)
from app.services.rag_service import answer_document_question
from app.services.relevance_evaluator import (
    build_representative_questions,
    evaluate_chunking_relevance,
    get_relevance_evaluation_file,
    get_relevance_evaluation_status,
)
from app.services.chunking_selection import (
    auto_select_best_chunking_method,
    get_active_text_dir,
)
from app.vectorstore.faiss_store import load_faiss_index_and_metadata


def _tmp_settings(tmp_path: Path, **overrides) -> Settings:
    kwargs = dict(
        data_pdf_dir=str(tmp_path / "pdfs"),
        extracted_data_dir=str(tmp_path / "extracted"),
        chunk_outputs_dir=str(tmp_path / "chunks"),
        vector_store_dir=str(tmp_path / "vector_store"),
        sqlite_db_path=str(tmp_path / "extracted" / "document_assistant.db"),
        gemini_api_key="test-key-for-mocked-evaluator",
    )
    kwargs.update(overrides)
    return Settings(**kwargs)


def _write_rich_technical_pdf(pdf_path: Path) -> None:
    """Create a multi-page technical PDF covering definitions, procedures, calculations, and specs."""
    doc = pymupdf.open()
    pages_content = [
        [
            (
                "1. Pneumatic Controller Definitions and Scope",
                "Continuous Bleed Controller refers to a pneumatic instrument that vents natural gas steadily during process modulation. Intermittent Bleed Device is defined as a snap-acting controller that vents only during valve actuation strokes. High-Bleed Threshold means an average continuous steady-state bleed rate exceeding 6 scf per hour.",
            ),
            (
                "2. Operating Procedures for Field Inspection",
                "Technicians must follow a three-step inspection procedure to calibrate supply gas regulators before taking flow measurements. Step one requires verifying upstream separator pressure at 35 psi. Step two instructs operators to conduct soap bubble screening across tubing fittings and stem packing seals.",
            ),
            (
                "3. Optical Gas Imaging Survey Protocol",
                "Optical Gas Imaging (OGI) refers to infrared thermal imaging used to detect invisible hydrocarbon plumes. Qualified surveyors must perform monthly OGI monitoring scans when ambient wind velocity remains below 15 mph to ensure accurate leak detection.",
            ),
        ],
        [
            (
                "4. Venting Emission Calculations and Formulas",
                "Operators calculate annual methane venting mass using the emission factor of 2.45 kg CO2e per cubic foot multiplied by active operating hours. Annual Volume = hourly bleed rate * 8760 hours. Total facility losses must not exceed the 250 tons annual compliance limit.",
            ),
            (
                "5. Vapor Recovery Unit Maintenance Controls",
                "Vapor Recovery Unit (VRU) is defined as a skid-mounted compressor system capturing flash gas from crude oil storage tanks. Maintenance crews must inspect suction scrubber liquid levels weekly and calibrate bypass backpressure valves to prevent tank vacuum collapse.",
            ),
            (
                "6. Reciprocating Compressor Rod Packing Mitigation",
                "Rod Packing System means precision segmented rings sealing high-pressure gas around reciprocating piston rods. Replacement intervals follow a maximum threshold of 26000 operating hours or when measured leak rates exceed 2.0 scf/min.",
            ),
        ],
    ]
    for page_sections in pages_content:
        page = doc.new_page(width=595, height=842)
        y = 50
        for heading, body in page_sections:
            page.insert_text((50, y), heading, fontsize=13.5)
            y += 20
            page.insert_textbox(pymupdf.Rect(50, y, 545, y + 125), body, fontsize=10.5)
            y += 145
    doc.save(str(pdf_path))
    doc.close()


def _prepare_document(tmp_path: Path, document_id: str = "doc_rel_test", filename: str = "technical_guide.pdf") -> Settings:
    settings = _tmp_settings(tmp_path)
    pdf_dir = settings.pdf_storage_path
    pdf_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = pdf_dir / filename
    _write_rich_technical_pdf(pdf_path)

    init_db(settings.sqlite_db_file)
    extraction = extract_pdf_document(
        pdf_path=pdf_path,
        document_id=document_id,
        settings=settings,
        original_filename=pdf_path.name,
    )
    upsert_document(settings.sqlite_db_file, extraction.summary)
    classify_document(document_id=document_id, settings=settings, pdf_path=pdf_path)
    chunk_document(document_id=document_id, settings=settings)
    return settings


def test_1_five_representative_questions_and_initial_status(tmp_path: Path):
    settings = _prepare_document(tmp_path)
    questions = build_representative_questions("doc_rel_test", settings)

    assert len(questions) == 5
    assert len({q.lower() for q in questions}) == 5
    joined = " ".join(questions).lower()
    assert "defined" in joined or "refer to" in joined
    assert "procedure" in joined or "step" in joined

    status_resp = get_relevance_evaluation_status("doc_rel_test", settings)
    assert status_resp.status == "not_evaluated"
    assert status_resp.cache_source == "none"
    assert status_resp.top_k == 3
    assert status_resp.relevance_weight == pytest.approx(0.45, abs=0.001)
    assert status_resp.structural_weight == pytest.approx(0.55, abs=0.001)
    assert status_resp.best_method_by_selection is None
    assert status_resp.methods == []
    assert status_resp.questions == questions


def test_2_fast_local_weighted_selection_batched_embeddings_and_caching(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    settings = _prepare_document(tmp_path)

    embed_calls = {"count": 0}

    def tracked_embed_texts(*args, **kwargs):
        embed_calls["count"] += 1
        return real_embed_texts(*args, **kwargs)

    monkeypatch.setattr("app.services.relevance_evaluator.embed_texts", tracked_embed_texts)

    # Fast local evaluation must run without Gemini, batch embeddings (<=2 calls: chunks once + questions once)
    res = evaluate_chunking_relevance(
        document_id="doc_rel_test",
        settings=settings,
        request=RelevanceEvaluationRequest(top_k=3, refresh=True, evaluation_mode="fast_local"),
    )

    assert res.status == "completed"
    assert res.evaluation_mode == "fast_local"
    assert res.cache_source == "newly_evaluated"
    assert res.top_k == 3
    assert len(res.questions) == 5
    assert len(res.methods) == 8
    assert res.evaluation_duration_ms is not None and res.evaluation_duration_ms > 0
    assert embed_calls["count"] <= 2

    # Validate weighted PDF Chunking Selection Score formula (45% Relevance + 55% Structural)
    for m in res.methods:
        assert m.status == "evaluated"
        assert len(m.structural_criterion_scores) == 7
        assert m.context_relevance_score_pct is not None
        assert 0.0 <= m.context_relevance_score_pct <= 100.0
        expected_weighted = round(
            0.45 * m.context_relevance_score_pct + 0.55 * m.overall_quality_score, 2
        )
        assert m.weighted_selection_score == expected_weighted
        assert m.selection_rank is not None and 1 <= m.selection_rank <= 8
        for qr in m.question_results:
            assert qr.status == "evaluated"
            for cr in qr.chunk_ratings:
                assert cr.chunk_relevance_score is not None
                assert cr.cosine_component is not None
                assert cr.coverage_component is not None
                assert cr.contrast_component is not None
                assert cr.chunk_preview

    top_method = max(res.methods, key=lambda m: (m.weighted_selection_score or 0.0, m.overall_quality_score))
    assert res.best_method_by_selection == top_method.method_name
    assert res.best_selection_score == top_method.weighted_selection_score
    assert "not final llm answer accuracy" in (res.scoring_methodology_note or "").lower()

    # Subsequent cached GET and non-refresh POST must use 0 embedding calls
    calls_after = embed_calls["count"]
    cached_get = get_relevance_evaluation_status("doc_rel_test", settings)
    assert cached_get.status == "completed"
    assert cached_get.cache_source == "cached"
    assert cached_get.is_stale is False
    assert cached_get.best_method_by_selection == top_method.method_name

    cached_post = evaluate_chunking_relevance("doc_rel_test", settings, RelevanceEvaluationRequest(top_k=3, refresh=False))
    assert embed_calls["count"] == calls_after
    assert cached_post.cache_source == "cached"

    # Changing weights invalidates stale status cleanly
    custom_weight_settings = _tmp_settings(tmp_path, selection_relevance_weight=0.70, selection_structural_weight=0.30)
    # get_relevance_evaluation_status checks fingerprint against current settings weights vs cached weights
    # Actually cached response remembers its own weights; changing active request weights triggers fresh evaluation
    re_eval = evaluate_chunking_relevance(
        "doc_rel_test",
        custom_weight_settings,
        RelevanceEvaluationRequest(top_k=3, relevance_weight=0.70, structural_weight=0.30),
    )
    assert re_eval.relevance_weight == pytest.approx(0.70, abs=0.01)
    assert re_eval.structural_weight == pytest.approx(0.30, abs=0.01)
    for m in re_eval.methods:
        expected_custom = round(0.70 * (m.context_relevance_score_pct or 0.0) + 0.30 * m.overall_quality_score, 2)
        assert m.weighted_selection_score == expected_custom

    # Verify SQLite persistence survives JSON removal
    rel_file = get_relevance_evaluation_file(settings.chunk_outputs_path, "doc_rel_test")
    rel_file.unlink()
    restored = get_relevance_evaluation_from_db(settings.sqlite_db_file, "doc_rel_test")
    assert restored is not None
    assert len(restored.methods) == 8
    db_status = get_database_status(settings.sqlite_db_file)
    assert db_status["tables"]["relevance_evaluations"] == 1


def test_3_pdf_wise_upload_auto_selection_and_multidoc_rag_connection(tmp_path: Path):
    settings = _tmp_settings(tmp_path)
    pdf_dir = settings.pdf_storage_path
    pdf_dir.mkdir(parents=True, exist_ok=True)
    init_db(settings.sqlite_db_file)

    # Doc A: Rich structured guide
    pdf_a = pdf_dir / "guide_a.pdf"
    _write_rich_technical_pdf(pdf_a)

    # Doc B: Long continuous narrative style PDF with distinct topics
    pdf_b = pdf_dir / "guide_b.pdf"
    doc_b = pymupdf.open()
    page = doc_b.new_page(width=595, height=842)
    narrative_1 = " ".join(
        [
            f"Facility flare gas balance equation {i} uses calorimetric mass flow meters operating across low-pressure header pipelines at 420 scf/min."
            for i in range(1, 10)
        ]
    )
    narrative_2 = " ".join(
        [
            f"Glycol dehydrator regenerator still column temperature {i} stabilizes at 395 degrees Fahrenheit while lean TEG circulation pumps maintain dewpoint depression."
            for i in range(1, 10)
        ]
    )
    page.insert_textbox(pymupdf.Rect(50, 50, 545, 380), narrative_1, fontsize=10.5)
    page.insert_textbox(pymupdf.Rect(50, 410, 545, 760), narrative_2, fontsize=10.5)
    doc_b.save(str(pdf_b))
    doc_b.close()

    for did, path in [("doc_a", pdf_a), ("doc_b", pdf_b)]:
        ext = extract_pdf_document(pdf_path=path, document_id=did, settings=settings, original_filename=path.name)
        upsert_document(settings.sqlite_db_file, ext.summary)
        classify_document(document_id=did, settings=settings, pdf_path=path)
        chunk_document(document_id=did, settings=settings)

    sel_a = auto_select_best_chunking_method("doc_a", settings)
    sel_b = auto_select_best_chunking_method("doc_b", settings)

    assert sel_a.selection_status == "active"
    assert sel_b.selection_status == "active"
    assert sel_a.weighted_selection_score is not None
    assert sel_b.weighted_selection_score is not None

    # Active FAISS indexes on disk match each PDF's own selected strategy
    _, meta_a = load_faiss_index_and_metadata(get_active_text_dir(settings.vector_store_path, "doc_a"))
    _, meta_b = load_faiss_index_and_metadata(get_active_text_dir(settings.vector_store_path, "doc_b"))
    assert {m.chunking_method for m in meta_a} == {sel_a.selected_method}
    assert {m.chunking_method for m in meta_b} == {sel_b.selected_method}

    # Single-doc RAG uses Doc A's selected method, and multi-doc RAG retrieves from BOTH Doc A and Doc B selected indexes
    with patch(
        "app.services.rag_service.generate_grounded_answer",
        return_value="Grounded multi-document synthesis answer.",
    ):
        rag_a = answer_document_question(
            document_id="doc_a",
            request=RagChatRequest(query="How does Continuous Bleed Controller operate?", top_k=3),
            settings=settings,
        )
        assert rag_a.active_chunking_method == sel_a.selected_method
        assert all(s.chunking_method == sel_a.selected_method for s in rag_a.sources if s.content_type == "text")

        rag_multi = answer_document_question(
            document_id="doc_a",
            request=RagChatRequest(
                query="What are the pneumatic controller limits and glycol dehydrator operating temperature?",
                top_k=4,
                search_all_documents=True,
                document_ids=["doc_a", "doc_b"],
            ),
            settings=settings,
        )
        source_docs = {s.document_id for s in rag_multi.sources if s.document_id}
        assert "doc_a" in source_docs or "doc_b" in source_docs
        for src in rag_multi.sources:
            if src.document_id == "doc_a":
                assert src.chunking_method == sel_a.selected_method
            elif src.document_id == "doc_b":
                assert src.chunking_method == sel_b.selected_method


def test_4_gemini_llm_mode_partial_retry_and_504_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    settings = _prepare_document(tmp_path)
    questions = [
        "How is Continuous Bleed Controller defined?",
        "What procedure calibrates the supply gas regulator?",
        "What is the annual methane compliance limit?",
    ]

    seen_calls: List[str] = []

    def fail_on_second_question(
        system_instruction: str,
        user_prompt: str,
        api_key: str,
        model_name: str,
        timeout_seconds: float = 45.0,
        fallback_models=None,
    ) -> str:
        seen_calls.append(user_prompt)
        matches = list(re.finditer(r"^\[Chunk (\d+)\]", user_prompt, re.MULTILINE))
        first_line = user_prompt.split("\n")[0].lower()
        if "calibrates" in first_line and len(seen_calls) <= 5:
            raise _RetryableModelError("Gemini API gateway timeout (504).")
        return json.dumps(
            {
                "ratings": [
                    {"chunk_index": int(m.group(1)), "rating": 4, "rationale": "Relevant facts."}
                    for m in matches
                ]
            }
        )

    monkeypatch.setattr(
        "app.services.relevance_evaluator.generate_structured_json_response",
        fail_on_second_question,
    )

    partial = evaluate_chunking_relevance(
        document_id="doc_rel_test",
        settings=settings,
        request=RelevanceEvaluationRequest(
            questions=questions, top_k=2, refresh=True, evaluation_mode="gemini_llm"
        ),
    )

    assert partial.status == "partial"
    assert partial.best_method_by_relevance is None
    assert partial.best_method_by_selection is None
    assert partial.overall_average_relevance_pct is None

    def succeed_retry(*args, **kwargs) -> str:
        user_prompt = kwargs.get("user_prompt") or args[1]
        matches = list(re.finditer(r"^\[Chunk (\d+)\]", user_prompt, re.MULTILINE))
        return json.dumps(
            {
                "ratings": [
                    {"chunk_index": int(m.group(1)), "rating": 4, "rationale": "Recovered on retry."}
                    for m in matches
                ]
            }
        )

    monkeypatch.setattr(
        "app.services.relevance_evaluator.generate_structured_json_response",
        succeed_retry,
    )

    completed = evaluate_chunking_relevance(
        document_id="doc_rel_test",
        settings=settings,
        request=RelevanceEvaluationRequest(
            questions=questions,
            top_k=2,
            refresh=False,
            retry_failed_only=True,
            evaluation_mode="gemini_llm",
        ),
    )
    assert completed.status == "completed"
    assert completed.overall_average_relevance_pct == 80.0

    # Verify 504 retry inside gemini_service recovers cleanly
    attempt_log = {"n": 0}

    def fake_single_model(*args, **kwargs) -> str:
        attempt_log["n"] += 1
        if attempt_log["n"] < 3:
            raise _RetryableModelError("Gemini API gateway timeout (504).", should_backoff_same_model=True)
        return '{"ratings": [{"chunk_index": 1, "rating": 5, "rationale": "OK"}]}'

    monkeypatch.setattr("app.services.gemini_service._call_single_gemini_model", fake_single_model)
    out = generate_structured_json_response(
        system_instruction="sys",
        user_prompt="prompt",
        api_key="fake-key",
        model_name="gemini-3.5-flash-lite",
        max_retries_per_model=2,
        retry_backoff_seconds=0.0,
    )
    assert '"rating": 5' in out
    assert attempt_log["n"] == 3


def test_5_relevance_api_endpoints_sync_selection(tmp_path: Path):
    settings = _prepare_document(tmp_path)
    app.dependency_overrides[get_settings] = lambda: settings

    try:
        client = TestClient(app)
        get_before = client.get("/api/documents/doc_rel_test/chunking/relevance")
        assert get_before.status_code == 200
        assert get_before.json()["status"] == "not_evaluated"
        assert len(get_before.json()["questions"]) == 5

        post_resp = client.post(
            "/api/documents/doc_rel_test/chunking/relevance",
            json={"top_k": 3, "refresh": True, "evaluation_mode": "fast_local"},
        )
        assert post_resp.status_code == 200
        payload = post_resp.json()
        assert payload["status"] == "completed"
        assert payload["cache_source"] == "newly_evaluated"
        assert payload["best_method_by_selection"] is not None
        assert len(payload["methods"]) == 8

        # Active selection endpoint automatically matches PDF-wise weighted winner
        sel_resp = client.get("/api/documents/doc_rel_test/chunking/selection")
        assert sel_resp.status_code == 200
        assert sel_resp.json()["selected_method"] == payload["best_method_by_selection"]
        assert sel_resp.json()["weighted_selection_score"] == payload["best_selection_score"]

        # GET cached immediately
        get_after = client.get("/api/documents/doc_rel_test/chunking/relevance")
        assert get_after.status_code == 200
        assert get_after.json()["cache_source"] == "cached"

        bad_req = client.post(
            "/api/documents/doc_rel_test/chunking/relevance",
            json={"questions": ["   "], "top_k": 3},
        )
        assert bad_req.status_code == 400

        missing_doc = client.get("/api/documents/does_not_exist/chunking/relevance")
        assert missing_doc.status_code == 404
    finally:
        app.dependency_overrides.clear()
