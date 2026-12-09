import json
import re
from pathlib import Path
from typing import List

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.chunking.pipeline import chunk_document
from app.classification.classifier import classify_document
from app.core.config import Settings, get_settings
from app.db.database import get_database_status, init_db, upsert_document
from app.extraction.pdf_extractor import extract_pdf_document
from app.main import app
from app.schemas.chunking import ALL_CHUNKING_METHODS
from app.schemas.evaluation import RelevanceEvaluationRequest
from app.services.gemini_service import GeminiConfigurationError
from app.services.relevance_evaluator import (
    build_representative_questions,
    evaluate_chunking_relevance,
    get_relevance_evaluation_status,
)


def _tmp_settings(tmp_path: Path) -> Settings:
    return Settings(
        data_pdf_dir=str(tmp_path / "pdfs"),
        extracted_data_dir=str(tmp_path / "extracted"),
        chunk_outputs_dir=str(tmp_path / "chunks"),
        vector_store_dir=str(tmp_path / "vector_store"),
        sqlite_db_path=str(tmp_path / "extracted" / "document_assistant.db"),
        gemini_api_key="test-key-for-mocked-evaluator",
    )


def _write_sample_technical_pdf(pdf_path: Path) -> None:
    doc = pymupdf.open()
    page1 = doc.new_page(width=595, height=842)
    y = 55
    sections = [
        (
            "1. Pneumatic Controller Operation",
            "Continuous bleed pneumatic controllers modulate supply gas pressure to position a control valve actuator accurately. Process pressure transmitters feed a proportional signal to maintain target separator pressure.",
        ),
        (
            "2. Vapor Recovery Maintenance",
            "Technicians inspect suction scrubber levels, compressor rod packing seals, and pressure relief valves weekly to minimize fugitive methane venting across storage tank batteries.",
        ),
        (
            "3. Optical Gas Imaging Surveys",
            "Qualified surveyors use calibrated infrared cameras during calm wind conditions to locate hydrocarbon leaks around flange gaskets, thief hatches, and control manifold piping.",
        ),
    ]
    for heading, body in sections:
        page1.insert_text((50, y), heading, fontsize=14)
        y += 22
        page1.insert_textbox(pymupdf.Rect(50, y, 545, y + 95), body, fontsize=11)
        y += 120
    doc.save(str(pdf_path))
    doc.close()


def _prepare_document(tmp_path: Path, document_id: str = "doc_rel_test") -> Settings:
    settings = _tmp_settings(tmp_path)
    pdf_dir = settings.pdf_storage_path
    pdf_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = pdf_dir / "technical_guide.pdf"
    _write_sample_technical_pdf(pdf_path)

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


def test_1_build_representative_questions_and_not_evaluated_status(tmp_path: Path):
    settings = _prepare_document(tmp_path)
    questions = build_representative_questions("doc_rel_test", settings, max_questions=3)

    assert 1 <= len(questions) <= 3
    assert any("Pneumatic Controller" in q or "Vapor Recovery" in q for q in questions)

    status_resp = get_relevance_evaluation_status("doc_rel_test", settings)
    assert status_resp.status == "not_evaluated"
    assert status_resp.best_method_by_relevance is None
    assert status_resp.overall_average_relevance_pct is None
    assert status_resp.methods == []
    assert status_resp.questions == questions


def test_2_all_eight_methods_formula_blinding_and_winner_selection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    settings = _prepare_document(tmp_path)
    captured_prompts: List[str] = []

    def fake_structured_gemini(
        system_instruction: str,
        user_prompt: str,
        api_key: str,
        model_name: str,
        timeout_seconds: float = 30.0,
        fallback_models=None,
    ) -> str:
        captured_prompts.append(f"{system_instruction}\n{user_prompt}")

        # Verify prompt blinding: zero chunking method names or chunk IDs exposed to evaluator
        lower_prompt = user_prompt.lower()
        for forbidden in ALL_CHUNKING_METHODS:
            assert forbidden not in lower_prompt
        assert "_chunk_" not in lower_prompt
        assert "doc_rel_test" not in lower_prompt

        # Count [Chunk N] blocks in prompt and give deterministic content-based ratings
        matches = list(re.finditer(r"^\[Chunk (\d+)\]", user_prompt, re.MULTILINE))
        ratings = []
        for pos, match in enumerate(matches):
            idx = int(match.group(1))
            start = match.end()
            end = matches[pos + 1].start() if pos + 1 < len(matches) else len(user_prompt)
            block_lower = user_prompt[start:end].lower()
            if "pneumatic controller" in block_lower and "pneumatic" in lower_prompt.split("\n")[0]:
                score = 5
            elif "infrared cameras" in block_lower and "optical" in lower_prompt.split("\n")[0]:
                score = 4
            elif "suction scrubber" in block_lower:
                score = 3
            else:
                score = 2
            ratings.append(
                {
                    "chunk_index": idx,
                    "rating": score,
                    "rationale": f"Evaluated relevance score {score}/5 from passage evidence.",
                }
            )
        return json.dumps({"ratings": ratings})

    monkeypatch.setattr(
        "app.services.relevance_evaluator.generate_structured_json_response",
        fake_structured_gemini,
    )

    questions = [
        "How does a pneumatic controller work?",
        "What tools are used for optical gas imaging surveys?",
    ]
    result = evaluate_chunking_relevance(
        document_id="doc_rel_test",
        settings=settings,
        request=RelevanceEvaluationRequest(questions=questions, top_k=2, refresh=True),
    )

    assert result.status == "completed"
    assert result.top_k == 2
    assert result.questions == questions
    assert len(result.methods) == 8
    assert {m.method_name for m in result.methods} == set(ALL_CHUNKING_METHODS)
    assert len(captured_prompts) == 16  # 8 methods x 2 identical questions

    # Verify exact math: Relevance Score (%) = (Sum / Max) * 100
    for method_res in result.methods:
        assert method_res.status == "evaluated"
        assert method_res.total_chunks > 0
        assert method_res.average_chunk_size > 0
        assert 0.0 <= method_res.overall_quality_score <= 100.0
        assert method_res.sum_ratings is not None
        assert method_res.max_possible_ratings > 0
        expected_pct = round((method_res.sum_ratings / method_res.max_possible_ratings) * 100.0, 2)
        assert method_res.context_relevance_score_pct == expected_pct
        for q_res in method_res.question_results:
            assert q_res.status == "evaluated"
            q_sum = sum(c.relevance_rating or 0 for c in q_res.chunk_ratings)
            assert q_res.sum_ratings == q_sum
            assert q_res.max_possible_ratings == len(q_res.chunk_ratings) * 5

    # Winner matches maximum context_relevance_score_pct
    max_pct = max(m.context_relevance_score_pct or 0.0 for m in result.methods)
    assert result.best_relevance_score_pct == max_pct
    assert result.best_method_by_relevance is not None

    # Verify persistence on disk & SQLite
    cached = get_relevance_evaluation_status("doc_rel_test", settings)
    assert cached.status == "completed"
    assert cached.best_method_by_relevance == result.best_method_by_relevance
    db_status = get_database_status(settings.sqlite_db_file)
    assert db_status["tables"]["relevance_evaluations"] == 1


def test_3_api_failure_and_invalid_json_never_become_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    settings = _prepare_document(tmp_path)

    # Case A: Configuration error (missing API key / auth failure) -> failed status, score None (NOT 0.0)
    def raise_config_error(*args, **kwargs):
        raise GeminiConfigurationError("GEMINI_API_KEY is missing.")

    monkeypatch.setattr(
        "app.services.relevance_evaluator.generate_structured_json_response",
        raise_config_error,
    )

    failed_res = evaluate_chunking_relevance(
        document_id="doc_rel_test",
        settings=settings,
        request=RelevanceEvaluationRequest(questions=["What is a pneumatic controller?"], top_k=2, refresh=True),
    )
    assert failed_res.status == "failed"
    assert failed_res.overall_average_relevance_pct is None
    assert failed_res.best_method_by_relevance is None
    assert failed_res.best_relevance_score_pct is None
    assert failed_res.warning and "GEMINI_API_KEY" in failed_res.warning
    for m in failed_res.methods:
        assert m.status == "failed"
        assert m.context_relevance_score_pct is None
        assert m.sum_ratings is None

    # Case B: Invalid JSON or out-of-range rating -> failed question excluded cleanly, not scored as 0
    call_counter = {"n": 0}

    def mixed_invalid_and_valid(*args, **kwargs) -> str:
        call_counter["n"] += 1
        user_prompt = kwargs.get("user_prompt") or args[1]
        chunk_count = len(user_prompt.split("[Chunk ")) - 1
        if call_counter["n"] % 2 == 1:
            return "{not valid json"
        return json.dumps(
            {
                "ratings": [
                    {"chunk_index": i, "rating": 4, "rationale": "Valid score"}
                    for i in range(1, chunk_count + 1)
                ]
            }
        )

    monkeypatch.setattr(
        "app.services.relevance_evaluator.generate_structured_json_response",
        mixed_invalid_and_valid,
    )

    partial_res = evaluate_chunking_relevance(
        document_id="doc_rel_test",
        settings=settings,
        request=RelevanceEvaluationRequest(
            questions=["Question one?", "Question two?"],
            top_k=2,
            refresh=True,
        ),
    )
    assert partial_res.status == "partial"
    assert partial_res.warning is not None
    # Each method has 1 failed question (excluded) and 1 valid question (rated 4/5 = 80.0%)
    for m in partial_res.methods:
        assert m.status == "partial"
        assert m.valid_questions_count == 1
        assert m.context_relevance_score_pct == 80.0

    # Out-of-range rating (e.g. 9 instead of 0..5) also triggers safe failure
    def out_of_range_response(*args, **kwargs) -> str:
        return json.dumps({"ratings": [{"chunk_index": 1, "rating": 9, "rationale": "Invalid"}]})

    monkeypatch.setattr(
        "app.services.relevance_evaluator.generate_structured_json_response",
        out_of_range_response,
    )

    range_failed = evaluate_chunking_relevance(
        document_id="doc_rel_test",
        settings=settings,
        request=RelevanceEvaluationRequest(questions=["What is a pneumatic controller?"], top_k=1, refresh=True),
    )
    assert range_failed.status == "failed"
    for m in range_failed.methods:
        assert m.context_relevance_score_pct is None


def test_4_relevance_api_endpoints_end_to_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    settings = _prepare_document(tmp_path)

    def mock_ok(*args, **kwargs) -> str:
        user_prompt = kwargs.get("user_prompt") or args[1]
        chunk_count = len(user_prompt.split("[Chunk ")) - 1
        return json.dumps(
            {
                "ratings": [
                    {"chunk_index": i, "rating": 5 if i == 1 else 3, "rationale": "Good match"}
                    for i in range(1, chunk_count + 1)
                ]
            }
        )

    monkeypatch.setattr(
        "app.services.relevance_evaluator.generate_structured_json_response",
        mock_ok,
    )
    app.dependency_overrides[get_settings] = lambda: settings

    try:
        client = TestClient(app)
        get_before = client.get("/api/documents/doc_rel_test/chunking/relevance")
        assert get_before.status_code == 200
        assert get_before.json()["status"] == "not_evaluated"

        post_resp = client.post(
            "/api/documents/doc_rel_test/chunking/relevance",
            json={"questions": ["How does the pneumatic controller operate?"], "top_k": 2, "refresh": True},
        )
        assert post_resp.status_code == 200
        payload = post_resp.json()
        assert payload["status"] == "completed"
        assert len(payload["methods"]) == 8
        assert payload["overall_average_relevance_pct"] is not None

        get_after = client.get("/api/documents/doc_rel_test/chunking/relevance")
        assert get_after.status_code == 200
        assert get_after.json()["status"] == "completed"
        assert get_after.json()["best_method_by_relevance"] == payload["best_method_by_relevance"]

        bad_req = client.post(
            "/api/documents/doc_rel_test/chunking/relevance",
            json={"questions": ["   "], "top_k": 2},
        )
        assert bad_req.status_code == 400

        missing_doc = client.get("/api/documents/does_not_exist/chunking/relevance")
        assert missing_doc.status_code == 404
    finally:
        app.dependency_overrides.clear()
