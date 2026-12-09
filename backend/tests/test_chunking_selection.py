import hashlib
import json
import shutil
from pathlib import Path
from unittest.mock import patch

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.chunking.pipeline import chunk_document
from app.classification.classifier import classify_document
from app.core.config import Settings, get_settings
from app.extraction.pdf_extractor import extract_pdf_document
from app.main import app
from app.schemas.chunking import ALL_CHUNKING_METHODS, ChunkingParameters
from app.schemas.rag import RagChatRequest
from app.schemas.search import SemanticSearchRequest
from app.schemas.selection import ChunkingSelectionRequest
from app.services.chunking_selection import (
    InsufficientEvaluationEvidenceError,
    SAFE_FALLBACK_METHOD,
    get_active_text_backup_dir,
    get_active_text_dir,
    get_chunking_selection_status,
    select_chunking_method,
)
from app.services.image_retriever import retrieve_images_for_query
from app.services.rag_service import answer_document_question
from app.services.semantic_search import search_document
from app.services.table_retriever import retrieve_tables_for_query
from app.vectorstore.faiss_store import load_faiss_index_and_metadata

TGD9_DOCUMENT_ID = "2017_OGMP-TGD9-Casinghead-venting_CCAC_662883b9"


def _copy_tgd9_to_tmp(tmp_path: Path) -> Settings:
    prod = get_settings()
    if not (prod.chunk_outputs_path / TGD9_DOCUMENT_ID / "summary.json").is_file():
        pytest.skip("TGD9 chunk outputs not present in workspace.")

    ext_dir = tmp_path / "extracted"
    chk_dir = tmp_path / "chunks"
    vec_dir = tmp_path / "vectors"

    # Copy extracted files needed for TGD9 classification/tables/images
    for sub in ("classified", "metadata", "tables", "outlines"):
        src_file = prod.extracted_storage_path / sub / f"{TGD9_DOCUMENT_ID}.json"
        if src_file.is_file():
            dst = ext_dir / sub / f"{TGD9_DOCUMENT_ID}.json"
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_file, dst)

    src_img_dir = prod.extracted_storage_path / "images" / TGD9_DOCUMENT_ID
    if src_img_dir.is_dir():
        shutil.copytree(src_img_dir, ext_dir / "images" / TGD9_DOCUMENT_ID)

    # Copy original chunk outputs (without any pre-existing selection.json)
    shutil.copytree(prod.chunk_outputs_path / TGD9_DOCUMENT_ID, chk_dir / TGD9_DOCUMENT_ID)
    for extra in ("selection.json", "evaluation.json"):
        p = chk_dir / TGD9_DOCUMENT_ID / extra
        if p.is_file():
            p.unlink()

    # Copy existing vector store (tables + images + 8 text folders without active_text)
    if (prod.vector_store_path / TGD9_DOCUMENT_ID).is_dir():
        shutil.copytree(prod.vector_store_path / TGD9_DOCUMENT_ID, vec_dir / TGD9_DOCUMENT_ID)
        for active_sub in ("active_text", "active_text_backup"):
            d = vec_dir / TGD9_DOCUMENT_ID / active_sub
            if d.is_dir():
                shutil.rmtree(d)

    return Settings(
        data_pdf_dir=str(tmp_path / "pdfs"),
        extracted_data_dir=str(ext_dir),
        chunk_outputs_dir=str(chk_dir),
        vector_store_dir=str(vec_dir),
        gemini_api_key="unit-test-key",
        gemini_model="gemini-3.5-flash-lite",
    )


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_1_recommended_selection_updates_active_embeddings_search_and_rag(tmp_path: Path):
    settings = _copy_tgd9_to_tmp(tmp_path)

    tbl_hash_before = _sha256(settings.vector_store_path / TGD9_DOCUMENT_ID / "tables" / "index.faiss")
    img_hash_before = _sha256(settings.vector_store_path / TGD9_DOCUMENT_ID / "images" / "index.faiss")

    # 1. Accept recommended method on TGD9
    sel = select_chunking_method(
        document_id=TGD9_DOCUMENT_ID,
        request=ChunkingSelectionRequest(selection_type="recommended"),
        settings=settings,
    )

    # 2. Verify sentence_based (~83.72) is selected and active index built strictly from sentence_based chunks
    assert sel.selected_method == "sentence_based"
    assert sel.selection_type == "recommended"
    assert sel.quality_score == pytest.approx(83.72, abs=0.2)
    assert sel.embedding_status == "rebuilt"
    assert sel.active_index_vector_count == 60

    active_dir = get_active_text_dir(settings.vector_store_path, TGD9_DOCUMENT_ID)
    idx, meta = load_faiss_index_and_metadata(active_dir)
    assert idx.ntotal == 60
    assert len(meta) == 60
    assert {item.chunking_method for item in meta} == {"sentence_based"}

    # Table and image FAISS indexes remain untouched
    assert _sha256(settings.vector_store_path / TGD9_DOCUMENT_ID / "tables" / "index.faiss") == tbl_hash_before
    assert _sha256(settings.vector_store_path / TGD9_DOCUMENT_ID / "images" / "index.faiss") == img_hash_before

    # 3 & 4. Semantic Search retrieves strictly from active selected method (+ tables, not other 7 methods)
    search_res = search_document(
        document_id=TGD9_DOCUMENT_ID,
        request=SemanticSearchRequest(query="What is casinghead gas?", top_k=5),
        settings=settings,
    )
    assert search_res.active_chunking_method == "sentence_based"
    assert "active_text" in search_res.searched_stores
    text_hits = [r for r in search_res.results if r.content_type == "text"]
    assert len(text_hits) >= 1
    assert all(r.chunking_method == "sentence_based" for r in text_hits)

    # 5. RAG uses active selected method chunks and propagates metadata
    with patch(
        "app.services.rag_service.generate_grounded_answer",
        return_value="Casinghead gas collects in the annular space between casing and tubing (Page 1).",
    ):
        rag_res = answer_document_question(
            document_id=TGD9_DOCUMENT_ID,
            request=RagChatRequest(query="What is casinghead gas?", top_k=5),
            settings=settings,
        )
    assert rag_res.active_chunking_method == "sentence_based"
    assert rag_res.selection_type == "recommended"
    text_sources = [s for s in rag_res.sources if s.content_type == "text"]
    assert len(text_sources) >= 1
    assert all(s.chunking_method == "sentence_based" for s in text_sources)


def test_2_manual_switch_backup_persistence_reuse_and_stale_detection(tmp_path: Path):
    settings = _copy_tgd9_to_tmp(tmp_path)

    # Start by accepting recommended (sentence_based)
    first = select_chunking_method(
        TGD9_DOCUMENT_ID,
        ChunkingSelectionRequest(selection_type="recommended"),
        settings,
    )
    assert first.selected_method == "sentence_based"

    # 6 & 7. Switch manually to semantic -> backs up previous index & rebuilds strictly with semantic chunks
    switched = select_chunking_method(
        TGD9_DOCUMENT_ID,
        ChunkingSelectionRequest(selection_type="manual", method="semantic"),
        settings,
    )
    assert switched.selected_method == "semantic"
    assert switched.selection_type == "manual"
    assert switched.embedding_status == "rebuilt"
    assert switched.active_index_vector_count == 72
    assert switched.backup_available is True

    backup_dir = get_active_text_backup_dir(settings.vector_store_path, TGD9_DOCUMENT_ID)
    _, backup_meta = load_faiss_index_and_metadata(backup_dir)
    assert {item.chunking_method for item in backup_meta} == {"sentence_based"}

    active_dir = get_active_text_dir(settings.vector_store_path, TGD9_DOCUMENT_ID)
    _, active_meta = load_faiss_index_and_metadata(active_dir)
    assert {item.chunking_method for item in active_meta} == {"semantic"}

    # 9. Re-selecting same method ("semantic") reuses existing index without calling embed_texts
    with patch("app.services.chunking_selection.embed_texts") as mock_embed:
        reused = select_chunking_method(
            TGD9_DOCUMENT_ID,
            ChunkingSelectionRequest(selection_type="manual", method="semantic"),
            settings,
        )
    mock_embed.assert_not_called()
    assert reused.embedding_status == "reused"
    assert reused.selected_method == "semantic"

    # 8. Simulate backend restart (fresh Settings instance + TestClient API call) -> persisted selection intact
    restarted_settings = Settings(
        data_pdf_dir=settings.data_pdf_dir,
        extracted_data_dir=settings.extracted_data_dir,
        chunk_outputs_dir=settings.chunk_outputs_dir,
        vector_store_dir=settings.vector_store_dir,
    )
    app.dependency_overrides[get_settings] = lambda: restarted_settings
    try:
        client = TestClient(app)
        status_resp = client.get(f"/api/documents/{TGD9_DOCUMENT_ID}/chunking/selection")
        assert status_resp.status_code == 200
        status_data = status_resp.json()
        assert status_data["has_selection"] is True
        assert status_data["selected_method"] == "semantic"
        assert status_data["selection_type"] == "manual"
        assert status_data["is_stale"] is False

        # Search via API after restart still uses semantic only
        search_http = client.post(
            f"/api/documents/{TGD9_DOCUMENT_ID}/search",
            json={"query": "casinghead gas venting", "top_k": 5},
        )
        assert search_http.status_code == 200
        s_json = search_http.json()
        assert s_json["active_chunking_method"] == "semantic"
        assert all(
            r["chunking_method"] == "semantic"
            for r in s_json["results"]
            if r["content_type"] == "text"
        )
    finally:
        app.dependency_overrides.clear()

    # 10. Modify chunk outputs -> stale selection & index detected cleanly
    chunk_document(
        document_id=TGD9_DOCUMENT_ID,
        settings=restarted_settings,
        params=ChunkingParameters(semantic_max_chars=700, semantic_min_chars=100),
    )
    stale_status = get_chunking_selection_status(TGD9_DOCUMENT_ID, restarted_settings)
    assert stale_status.is_stale is True
    assert stale_status.selection_status == "stale"
    assert stale_status.embedding_status == "stale"

    # Search auto-synchronizes the stale active index to updated semantic chunks without mixing methods
    synced_search = search_document(
        TGD9_DOCUMENT_ID,
        SemanticSearchRequest(query="casinghead gas", top_k=4),
        restarted_settings,
    )
    assert synced_search.active_chunking_method == "semantic"
    after_sync_status = get_chunking_selection_status(TGD9_DOCUMENT_ID, restarted_settings)
    assert after_sync_status.is_stale is False
    assert after_sync_status.embedding_status == "ready"


def test_3_tables_images_and_all_eight_chunk_files_remain_intact(tmp_path: Path):
    settings = _copy_tgd9_to_tmp(tmp_path)

    select_chunking_method(
        TGD9_DOCUMENT_ID,
        ChunkingSelectionRequest(selection_type="manual", method="paragraph_based"),
        settings,
    )

    # 11. Table 9.2 retrieval still works independently
    tbl_res = retrieve_tables_for_query(TGD9_DOCUMENT_ID, "Show me Table 9.2.", settings)
    assert tbl_res.is_table_query is True
    assert len(tbl_res.tables) == 1
    assert tbl_res.tables[0].table_number == "Table 9.2"

    # 12. Exhibit B image retrieval still works independently
    img_res = retrieve_images_for_query(TGD9_DOCUMENT_ID, "Show me Exhibit B.", settings)
    assert img_res.is_image_query is True
    assert {img.image_id for img in img_res.images} == {"image_0011", "image_0012"}

    # 13. All 8 original chunk JSON files remain preserved on disk
    methods_dir = settings.chunk_outputs_path / TGD9_DOCUMENT_ID / "methods"
    for method in ALL_CHUNKING_METHODS:
        assert (methods_dir / f"{method}.json").is_file()


def test_4_insufficient_evidence_guard_and_api_validation(tmp_path: Path):
    settings = Settings(
        data_pdf_dir=str(tmp_path / "pdfs"),
        extracted_data_dir=str(tmp_path / "extracted"),
        chunk_outputs_dir=str(tmp_path / "chunks"),
        vector_store_dir=str(tmp_path / "vectors"),
        min_meaningful_text_chars=25,
        min_alpha_chars=10,
    )
    settings.pdf_storage_path.mkdir(parents=True, exist_ok=True)
    tiny_pdf = settings.pdf_storage_path / "tiny.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 60), "Short note.", fontsize=12)
    doc.save(str(tiny_pdf))
    doc.close()

    extract_pdf_document(pdf_path=tiny_pdf, document_id="doc_tiny_sel", settings=settings, original_filename="tiny.pdf")
    classify_document(document_id="doc_tiny_sel", settings=settings, pdf_path=tiny_pdf)
    chunk_document(document_id="doc_tiny_sel", settings=settings)

    # 14a. Automatic recommended selection refuses by default when evidence is insufficient
    with pytest.raises(InsufficientEvaluationEvidenceError):
        select_chunking_method(
            "doc_tiny_sel",
            ChunkingSelectionRequest(selection_type="recommended", allow_fallback=False),
            settings,
        )

    # 14b. Explicit allow_fallback=True uses documented SAFE_FALLBACK_METHOD cleanly
    fb = select_chunking_method(
        "doc_tiny_sel",
        ChunkingSelectionRequest(selection_type="recommended", allow_fallback=True),
        settings,
    )
    assert fb.selected_method == SAFE_FALLBACK_METHOD
    assert fb.selection_status == "insufficient_evidence_fallback"

    # 14c. API validation rejects arbitrary method names and 404 on unknown documents
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        client = TestClient(app)
        invalid = client.post(
            "/api/documents/doc_tiny_sel/chunking/select",
            json={"selection_type": "manual", "method": "invented_bad_method"},
        )
        assert invalid.status_code == 422

        missing_doc = client.get("/api/documents/non_existent_doc_xyz/chunking/selection")
        assert missing_doc.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_5_switching_back_to_recommended_restores_active_index_and_search(tmp_path: Path):
    settings = _copy_tgd9_to_tmp(tmp_path)

    initial = select_chunking_method(
        TGD9_DOCUMENT_ID,
        ChunkingSelectionRequest(selection_type="recommended"),
        settings,
    )
    assert initial.selected_method == "sentence_based"
    assert initial.active_index_vector_count == 60

    switched = select_chunking_method(
        TGD9_DOCUMENT_ID,
        ChunkingSelectionRequest(selection_type="manual", method="semantic"),
        settings,
    )
    assert switched.selected_method == "semantic"
    assert switched.active_index_vector_count == 72

    restored = select_chunking_method(
        TGD9_DOCUMENT_ID,
        ChunkingSelectionRequest(selection_type="recommended"),
        settings,
    )
    assert restored.selected_method == "sentence_based"
    assert restored.selection_type == "recommended"
    assert restored.active_index_vector_count == 60

    search_after = search_document(
        TGD9_DOCUMENT_ID,
        SemanticSearchRequest(query="What are the mitigation options?", top_k=5),
        settings,
    )
    assert search_after.active_chunking_method == "sentence_based"
    assert search_after.searched_stores[0] == "active_text"
    assert all(
        r.chunking_method == "sentence_based"
        for r in search_after.results
        if r.content_type == "text"
    )


def test_6_upload_automatically_evaluates_selects_best_method_and_powers_rag(tmp_path: Path):
    """End-to-end flow: PDF upload -> 8-method eval -> auto best selection -> FAISS -> RAG."""
    from app.services.gemini_service import GROUNDING_SYSTEM_INSTRUCTION

    assert "beginner-friendly" in GROUNDING_SYSTEM_INSTRUCTION
    assert "The requested information is not available in the provided document context." in GROUNDING_SYSTEM_INSTRUCTION

    settings = Settings(
        data_pdf_dir=str(tmp_path / "pdfs"),
        extracted_data_dir=str(tmp_path / "extracted"),
        chunk_outputs_dir=str(tmp_path / "chunks"),
        vector_store_dir=str(tmp_path / "vector_store"),
        gemini_api_key="unit-test-key",
        gemini_model="gemini-3.5-flash-lite",
    )

    # Create a rich multi-section technical PDF so 8-method evaluation finds a real winner
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    y = 55
    for heading, body in [
        (
            "1. Casinghead Gas Venting Overview",
            "Casinghead gas is associated natural gas that collects in the annular space between the casing and production tubing in an oil well. " * 3,
        ),
        (
            "2. Compressor Vapor Recovery Systems",
            "Operators install a rotary compressor or vapor recovery unit (VRU) at the wellhead to capture low-pressure gas and route it into gathering pipelines. " * 3,
        ),
        (
            "3. Enclosed Flare Mitigation",
            "When gas sales pipelines are unavailable, routing casinghead gas to an enclosed flare combusts methane and reduces hydrocarbon emissions safely. " * 3,
        ),
    ]:
        page.insert_text((50, y), heading, fontsize=13)
        y += 22
        page.insert_textbox(pymupdf.Rect(50, y, 545, y + 120), body, fontsize=10.5)
        y += 140
    pdf_bytes = doc.tobytes()
    doc.close()

    app.dependency_overrides[get_settings] = lambda: settings
    try:
        client = TestClient(app)
        up_res = client.post(
            "/api/documents/upload",
            files={"file": ("technical_venting_guide.pdf", pdf_bytes, "application/pdf")},
        )
        assert up_res.status_code == 201
        doc_id = up_res.json()["document_id"]

        # 8-method weighted evaluation already computed & PDF-wise winner automatically selected
        rel_res = client.get(f"/api/documents/{doc_id}/chunking/relevance")
        assert rel_res.status_code == 200
        rel_data = rel_res.json()
        assert rel_data["status"] == "completed"
        assert len(rel_data["methods"]) == 8
        expected_winner = rel_data["best_method_by_selection"]
        assert expected_winner is not None

        sel_res = client.get(f"/api/documents/{doc_id}/chunking/selection")
        assert sel_res.status_code == 200
        sel_data = sel_res.json()
        assert sel_data["has_selection"] is True
        assert sel_data["selected_method"] == expected_winner
        assert sel_data["weighted_selection_score"] == rel_data["best_selection_score"]
        assert sel_data["selection_status"] == "active"
        assert sel_data["active_index_vector_count"] > 0
        assert sel_data["is_stale"] is False

        # Active FAISS directory stores strictly the automatically selected method's vectors
        active_dir = get_active_text_dir(settings.vector_store_path, doc_id)
        idx, meta = load_faiss_index_and_metadata(active_dir)
        assert idx.ntotal == sel_data["active_index_vector_count"]
        assert {m.chunking_method for m in meta} == {expected_winner}

        # Chatbot endpoint automatically retrieves using that selected winning method
        with patch(
            "app.services.rag_service.generate_grounded_answer",
            return_value="Casinghead gas is natural gas trapped between well pipes. A compressor captures it so it is not wasted (Page 1).",
        ):
            chat_res = client.post(
                f"/api/documents/{doc_id}/chat",
                json={"query": "What is casinghead gas and how is it recovered?", "top_k": 5},
            )
        assert chat_res.status_code == 200
        chat_data = chat_res.json()
        assert chat_data["active_chunking_method"] == expected_winner
        assert chat_data["retrieved_chunks"] >= 1
        assert all(
            src["chunking_method"] == expected_winner
            for src in chat_data["sources"]
            if src["content_type"] == "text"
        )
    finally:
        app.dependency_overrides.clear()


