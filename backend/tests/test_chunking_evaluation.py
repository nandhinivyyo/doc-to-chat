import io
import json
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.chunking.pipeline import chunk_document
from app.classification.classifier import classify_document
from app.core.config import Settings, get_settings
from app.extraction.pdf_extractor import extract_pdf_document
from app.main import app
from app.schemas.chunking import ALL_CHUNKING_METHODS, ChunkingParameters
from app.schemas.evaluation import EvaluationWeights
from app.services.chunking_evaluator import evaluate_document_chunking

TGD9_DOCUMENT_ID = "2017_OGMP-TGD9-Casinghead-venting_CCAC_662883b9"


def _tmp_settings(tmp_path: Path) -> Settings:
    return Settings(
        data_pdf_dir=str(tmp_path / "pdfs"),
        extracted_data_dir=str(tmp_path / "extracted"),
        chunk_outputs_dir=str(tmp_path / "chunks"),
        vector_store_dir=str(tmp_path / "vectors"),
        min_meaningful_text_chars=25,
        min_alpha_chars=10,
        ocr_dpi=150,
    )


def _process_pdf_for_test(pdf_path: Path, doc_id: str, settings: Settings) -> None:
    extract_pdf_document(pdf_path=pdf_path, document_id=doc_id, settings=settings, original_filename=pdf_path.name)
    classify_document(document_id=doc_id, settings=settings, pdf_path=pdf_path)
    chunk_document(document_id=doc_id, settings=settings)


def _write_long_paragraph_pdf(pdf_path: Path) -> None:
    doc = pymupdf.open()
    page1 = doc.new_page(width=595, height=842)
    long_para_1 = " ".join(
        [
            f"Compressor station telemetry record {i} confirms steady pressure maintenance across wellhead gathering lines without unexpected shutdowns."
            for i in range(1, 14)
        ]
    )
    long_para_2 = " ".join(
        [
            f"Engineering inspection cycle {i} measures annular pressure, glycol dehydration throughput, and vapor recovery recovery rates across satellite manifolds."
            for i in range(1, 13)
        ]
    )
    rect1 = pymupdf.Rect(50, 50, 545, 380)
    rect2 = pymupdf.Rect(50, 410, 545, 760)
    page1.insert_textbox(rect1, long_para_1, fontsize=10.5)
    page1.insert_textbox(rect2, long_para_2, fontsize=10.5)
    doc.save(str(pdf_path))
    doc.close()


def _write_multi_section_pdf(pdf_path: Path) -> None:
    doc = pymupdf.open()
    page1 = doc.new_page(width=595, height=842)
    y = 55
    sections = [
        (
            "1. Emission Quantification Scope",
            "Operators measure gas flow volumes from producing wells using calibrated ultrasonic meters. Continuous logging captures diurnal pressure fluctuations.",
        ),
        (
            "2. Vapor Recovery Equipment",
            "Wellhead compressors route low-pressure associated gas into gathering pipelines for commercial sale. Automated suction controls prevent vacuum air intrusion.",
        ),
        (
            "3. Flare Combustion Controls",
            "High-efficiency enclosed flares destroy volatile hydrocarbons when sales pipeline capacity is constrained. Pilot thermocouple monitors verify continuous ignition.",
        ),
        (
            "4. Periodic Field Audits",
            "Technicians conduct quarterly optical gas imaging surveys around casing valves and thief hatches. Detected leaks receive repair scheduling within fifteen days.",
        ),
    ]
    for heading, body in sections:
        page1.insert_text((50, y), heading, fontsize=14)
        y += 22
        page1.insert_textbox(pymupdf.Rect(50, y, 545, y + 95), body, fontsize=11)
        y += 120
    doc.save(str(pdf_path))
    doc.close()


def _write_tables_and_images_pdf(pdf_path: Path) -> None:
    doc = pymupdf.open()
    page1 = doc.new_page(width=595, height=842)
    page1.insert_text((50, 55), "Equipment Monitoring Overview", fontsize=15)
    page1.insert_textbox(
        pymupdf.Rect(50, 80, 545, 140),
        "Field facilities track pressure valves and compressors using telemetry tables and site diagrams. Inspectors review photographic records during annual audits.",
        fontsize=11,
    )

    x_cols = [50, 210, 370, 520]
    y_rows = [165, 195, 225, 255]
    for y in y_rows:
        page1.draw_line((x_cols[0], y), (x_cols[-1], y))
    for x in x_cols:
        page1.draw_line((x, y_rows[0]), (x, y_rows[-1]))
    rows_txt = [
        ["Unit", "Type", "Status"],
        ["Comp-01", "Rotary", "Active"],
        ["Flare-02", "Enclosed", "Standby"],
    ]
    for r_i, row in enumerate(rows_txt):
        for c_i, cell in enumerate(row):
            page1.insert_text((x_cols[c_i] + 8, y_rows[r_i] + 20), cell, fontsize=10)

    img = Image.new("RGB", (260, 140), color=(240, 245, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([20, 20, 240, 120], outline=(30, 80, 180), width=4)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    page1.insert_image(pymupdf.Rect(50, 300, 310, 440), stream=buf.getvalue())
    page1.insert_text((50, 460), "Figure 1: Wellhead compressor enclosure layout.", fontsize=10.5)

    doc.save(str(pdf_path))
    doc.close()


def test_1_tgd9_all_eight_methods_evaluated_with_valid_ranges_and_cache():
    settings = get_settings()
    if not (settings.chunk_outputs_path / TGD9_DOCUMENT_ID / "summary.json").is_file():
        pytest.skip("TGD9 chunk outputs not present in workspace.")

    eval_res = evaluate_document_chunking(TGD9_DOCUMENT_ID, settings, force_recompute=True)
    assert eval_res.document_id == TGD9_DOCUMENT_ID
    assert len(eval_res.methods) == 8
    assert {m.method_name for m in eval_res.methods} == set(ALL_CHUNKING_METHODS)

    by_method = {m.method_name: m for m in eval_res.methods}
    for m in eval_res.methods:
        assert 0.0 <= m.overall_quality_score <= 100.0
        assert m.total_chunks > 0
        assert 0.0 <= m.content_coverage <= 1.0
        assert 0.0 <= m.duplication_rate <= 1.0
        assert len(m.individual_criterion_scores) == 7
        assert m.evaluation_explanation
        for crit in m.individual_criterion_scores.values():
            if crit.available:
                assert crit.score is not None
                assert 0.0 <= crit.score <= 100.0

    # Fixed-size / sliding window should report real boundary violations while sentence_based preserves sentences cleanly
    assert by_method["fixed_size"].sentence_boundary_violations > by_method["sentence_based"].sentence_boundary_violations
    assert by_method["fixed_size"].paragraph_boundary_violations > by_method["paragraph_based"].paragraph_boundary_violations

    # Sliding window intentional ~50% overlap must NOT be penalized heavily on duplication_control
    sw = by_method["sliding_window"]
    assert sw.duplication_rate >= 0.40
    assert sw.intentional_overlap_rate == pytest.approx(0.50, abs=0.01)
    assert (sw.individual_criterion_scores["duplication_control"].score or 0.0) >= 85.0

    # Winner is chosen dynamically from top score
    assert eval_res.recommendation.recommended_method == eval_res.methods[0].method_name
    assert eval_res.recommendation.recommended_score == eval_res.methods[0].overall_quality_score
    assert eval_res.recommendation.status in {"recommended", "close_tie"}

    # Persisted evaluation.json must exist and match fingerprint on reload
    eval_file = settings.chunk_outputs_path / TGD9_DOCUMENT_ID / "evaluation.json"
    assert eval_file.is_file()
    cached = evaluate_document_chunking(TGD9_DOCUMENT_ID, settings, force_recompute=False)
    assert cached.evaluated_at == eval_res.evaluated_at
    assert cached.chunks_fingerprint == eval_res.chunks_fingerprint


def test_2_long_paragraphs_pdf_and_multi_section_pdf_produce_document_specific_results(tmp_path: Path):
    settings = _tmp_settings(tmp_path)
    pdf_dir = settings.pdf_storage_path
    pdf_dir.mkdir(parents=True, exist_ok=True)

    long_pdf = pdf_dir / "long_paragraphs.pdf"
    sec_pdf = pdf_dir / "multi_sections.pdf"
    _write_long_paragraph_pdf(long_pdf)
    _write_multi_section_pdf(sec_pdf)

    _process_pdf_for_test(long_pdf, "doc_long_para", settings)
    _process_pdf_for_test(sec_pdf, "doc_multi_sec", settings)

    eval_long = evaluate_document_chunking("doc_long_para", settings)
    eval_sec = evaluate_document_chunking("doc_multi_sec", settings)

    assert len(eval_long.methods) == 8
    assert len(eval_sec.methods) == 8

    # In long-paragraph PDF (>1500 chars/para), paragraph_based keeps huge single chunks > max limit, harming size consistency
    long_by_m = {m.method_name: m for m in eval_long.methods}
    assert long_by_m["paragraph_based"].maximum_chunk_size > 1200
    size_crit = long_by_m["paragraph_based"].individual_criterion_scores["chunk_size_consistency"]
    assert size_crit.score is not None and size_crit.score < 60.0

    # Document scores & metrics genuinely differ across documents (not hardcoded)
    sec_by_m = {m.method_name: m for m in eval_sec.methods}
    assert (
        long_by_m["paragraph_based"].overall_quality_score
        != sec_by_m["paragraph_based"].overall_quality_score
    )
    assert eval_long.chunks_fingerprint != eval_sec.chunks_fingerprint


def test_3_tables_and_images_pdf_evaluates_cleanly_and_handles_rechunk_invalidation(tmp_path: Path):
    settings = _tmp_settings(tmp_path)
    pdf_dir = settings.pdf_storage_path
    pdf_dir.mkdir(parents=True, exist_ok=True)

    ti_pdf = pdf_dir / "tables_images.pdf"
    _write_tables_and_images_pdf(ti_pdf)
    _process_pdf_for_test(ti_pdf, "doc_tables_imgs", settings)

    eval1 = evaluate_document_chunking("doc_tables_imgs", settings)
    assert len(eval1.methods) == 8
    assert all(0.0 <= m.overall_quality_score <= 100.0 for m in eval1.methods)

    # Re-chunking with modified parameters must invalidate fingerprint and recompute automatically
    chunk_document(
        document_id="doc_tables_imgs",
        settings=settings,
        params=ChunkingParameters(fixed_chunk_size=300, fixed_overlap=30),
    )
    eval2 = evaluate_document_chunking("doc_tables_imgs", settings)
    assert eval2.chunks_fingerprint != eval1.chunks_fingerprint
    assert eval2.evaluated_at >= eval1.evaluated_at


def test_4_configurable_weights_and_insufficient_evidence_transparency(tmp_path: Path):
    settings = _tmp_settings(tmp_path)
    pdf_dir = settings.pdf_storage_path
    pdf_dir.mkdir(parents=True, exist_ok=True)

    # Tiny PDF with insufficient clean text for comparative recommendation
    tiny_pdf = pdf_dir / "tiny.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 60), "Short note.", fontsize=12)
    doc.save(str(tiny_pdf))
    doc.close()

    extract_pdf_document(pdf_path=tiny_pdf, document_id="doc_tiny", settings=settings, original_filename="tiny.pdf")
    classify_document(document_id="doc_tiny", settings=settings, pdf_path=tiny_pdf)
    chunk_document(document_id="doc_tiny", settings=settings)

    eval_tiny = evaluate_document_chunking("doc_tiny", settings)
    assert eval_tiny.recommendation.status == "insufficient_evidence"
    assert eval_tiny.recommendation.recommended_method is None
    assert all(m.unavailable_criteria for m in eval_tiny.methods)

    # Verify custom configurable weights shift scoring mathematically
    sec_pdf = pdf_dir / "sec_custom.pdf"
    _write_multi_section_pdf(sec_pdf)
    _process_pdf_for_test(sec_pdf, "doc_sec_custom", settings)

    default_eval = evaluate_document_chunking("doc_sec_custom", settings, force_recompute=True)
    heavy_size_weights = EvaluationWeights(
        sentence_integrity=0.05,
        paragraph_integrity=0.05,
        semantic_coherence=0.05,
        context_preservation=0.05,
        chunk_size_consistency=0.70,
        content_coverage=0.05,
        duplication_control=0.05,
    )
    weighted_eval = evaluate_document_chunking(
        "doc_sec_custom", settings, weights=heavy_size_weights, force_recompute=True
    )
    assert {m.method_name: m.overall_quality_score for m in default_eval.methods} != {
        m.method_name: m.overall_quality_score for m in weighted_eval.methods
    }


def test_5_api_evaluation_endpoint_returns_persisted_results_and_404_for_missing():
    settings = get_settings()
    if not (settings.chunk_outputs_path / TGD9_DOCUMENT_ID / "summary.json").is_file():
        pytest.skip("TGD9 chunk outputs not present in workspace.")

    app.dependency_overrides[get_settings] = lambda: settings
    try:
        client = TestClient(app)
        resp = client.get(f"/api/documents/{TGD9_DOCUMENT_ID}/chunking/evaluation")
        assert resp.status_code == 200
        data = resp.json()
        assert data["document_id"] == TGD9_DOCUMENT_ID
        assert len(data["methods"]) == 8
        assert data["recommendation"]["recommended_method"] == data["methods"][0]["method_name"]
        assert "Chunking Quality Scores" in data["recommendation"]["evidence_note"]

        # Verify persistence JSON stored cleanly alongside chunks
        persisted = settings.chunk_outputs_path / TGD9_DOCUMENT_ID / "evaluation.json"
        assert persisted.is_file()
        parsed = json.loads(persisted.read_text(encoding="utf-8"))
        assert parsed["chunks_fingerprint"] == data["chunks_fingerprint"]

        missing = client.get("/api/documents/non_existent_doc_xyz/chunking/evaluation")
        assert missing.status_code == 404
    finally:
        app.dependency_overrides.clear()
