import hashlib
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import app
from app.schemas.rag import RagChatRequest
from app.services.image_retriever import (
    extract_requested_exhibit_label,
    is_image_request_query,
    retrieve_images_for_query,
)
from app.services.rag_service import (
    MISSING_IMAGE_REFUSAL_MESSAGE,
    answer_document_question,
)
from app.services.table_retriever import retrieve_tables_for_query
from app.vectorstore.image_index import (
    build_and_save_image_index,
    load_or_build_image_index,
)

TGD9_DOCUMENT_ID = "2017_OGMP-TGD9-Casinghead-venting_CCAC_662883b9"


def _require_tgd9() -> Settings:
    settings = get_settings()
    if not (settings.extracted_storage_path / "classified" / f"{TGD9_DOCUMENT_ID}.json").is_file():
        pytest.skip("TGD9 classified JSON not present in workspace.")
    return settings


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_1_image_index_builds_without_modifying_text_or_table_faiss():
    settings = _require_tgd9()
    doc_store = settings.vector_store_path / TGD9_DOCUMENT_ID
    existing_faiss_files = sorted(
        p for p in doc_store.rglob("index.faiss") if p.parent.name != "images"
    )
    assert len(existing_faiss_files) >= 8
    hashes_before = {p: _sha256(p) for p in existing_faiss_files}

    count, meta_path = build_and_save_image_index(TGD9_DOCUMENT_ID, settings)
    assert count == 5
    assert meta_path.is_file()
    assert meta_path.parent.name == "images"

    index, meta_items = load_or_build_image_index(TGD9_DOCUMENT_ID, settings)
    assert index.ntotal == 5
    assert len(meta_items) == 5
    assert all(item.content_type == "image" for item in meta_items)
    assert all(not item.metadata.get("is_decorative") for item in meta_items)
    indexed_ids = {item.chunk_id for item in meta_items}
    assert indexed_ids == {"image_0010", "image_0011", "image_0012", "image_0013", "image_0015"}

    hashes_after = {p: _sha256(p) for p in existing_faiss_files}
    assert hashes_before == hashes_after


def test_2_tgd9_exact_exhibit_queries():
    settings = _require_tgd9()

    res_a = retrieve_images_for_query(TGD9_DOCUMENT_ID, "Show me Exhibit A.", settings)
    assert res_a.is_image_query is True
    assert {img.image_id for img in res_a.images} == {"image_0010", "image_0013"}
    assert all(img.exhibit_label == "Exhibit A" for img in res_a.images)
    assert all(img.page_number == 9 for img in res_a.images)

    res_b = retrieve_images_for_query(TGD9_DOCUMENT_ID, "Show me Exhibit B.", settings)
    assert res_b.is_image_query is True
    assert {img.image_id for img in res_b.images} == {"image_0011", "image_0012"}
    assert all(img.exhibit_label == "Exhibit B" for img in res_b.images)
    assert all(img.page_number == 9 for img in res_b.images)

    res_c = retrieve_images_for_query(TGD9_DOCUMENT_ID, "Show me Exhibit C.", settings)
    assert res_c.is_image_query is True
    assert [img.image_id for img in res_c.images] == ["image_0015"]
    assert res_c.images[0].exhibit_label == "Exhibit C"
    assert res_c.images[0].page_number == 10


def test_3_tgd9_caption_and_contextual_queries():
    settings = _require_tgd9()

    res_comp = retrieve_images_for_query(
        TGD9_DOCUMENT_ID, "Show me the wellhead compressor image.", settings
    )
    assert res_comp.is_image_query is True
    assert {img.image_id for img in res_comp.images} == {"image_0011", "image_0012"}
    assert all(img.exhibit_label == "Exhibit B" for img in res_comp.images)

    res_opt_c = retrieve_images_for_query(
        TGD9_DOCUMENT_ID, "Show me the image related to Mitigation Option C.", settings
    )
    assert res_opt_c.is_image_query is True
    assert [img.image_id for img in res_opt_c.images] == ["image_0015"]
    assert res_opt_c.images[0].exhibit_label == "Exhibit C"

    res_all = retrieve_images_for_query(
        TGD9_DOCUMENT_ID, "Show all images related to casinghead gas venting.", settings, top_k=5
    )
    assert res_all.is_image_query is True
    assert len(res_all.images) >= 2
    assert any(img.image_id == "image_0010" for img in res_all.images)
    assert all(img.image_url.startswith(f"/api/documents/{TGD9_DOCUMENT_ID}/images/") for img in res_all.images)
    assert all(":\\" not in img.image_url and not img.image_url.startswith("/") is False for img in res_all.images)


def test_4_missing_and_unrelated_image_queries_refuse_gracefully():
    settings = _require_tgd9()

    assert extract_requested_exhibit_label("Show me Exhibit Z.") == "Exhibit Z"

    res_missing_phrase = retrieve_images_for_query(
        TGD9_DOCUMENT_ID, "Show me an image that does not exist.", settings
    )
    assert res_missing_phrase.is_image_query is True
    assert res_missing_phrase.images == []

    with patch("app.services.rag_service.generate_grounded_answer") as mock_gemini:
        resp1 = answer_document_question(
            document_id=TGD9_DOCUMENT_ID,
            request=RagChatRequest(query="Show me an image that does not exist.", top_k=5),
            settings=settings,
        )
        resp2 = answer_document_question(
            document_id=TGD9_DOCUMENT_ID,
            request=RagChatRequest(query="Show me Exhibit Z.", top_k=5),
            settings=settings,
        )

    mock_gemini.assert_not_called()
    assert resp1.answer == MISSING_IMAGE_REFUSAL_MESSAGE
    assert resp1.images == []
    assert resp2.answer == MISSING_IMAGE_REFUSAL_MESSAGE
    assert resp2.images == []


def test_5_api_images_search_index_chat_and_serving_endpoints():
    settings = _require_tgd9()
    app.dependency_overrides[get_settings] = lambda: Settings(
        gemini_api_key="unit-test-key",
        gemini_model="gemini-3.5-flash-lite",
        extracted_data_dir=str(settings.extracted_storage_path),
        chunk_outputs_dir=str(settings.chunk_outputs_path),
        vector_store_dir=str(settings.vector_store_path),
    )
    try:
        client = TestClient(app)

        idx_resp = client.post(f"/api/documents/{TGD9_DOCUMENT_ID}/images/index")
        assert idx_resp.status_code == 200
        assert idx_resp.json()["image_vectors"] == 5

        search_resp = client.post(
            f"/api/documents/{TGD9_DOCUMENT_ID}/images/search",
            json={"query": "Show me Exhibit C.", "top_k": 5},
        )
        assert search_resp.status_code == 200
        search_data = search_resp.json()
        assert search_data["total_found"] == 1
        assert search_data["results"][0]["image_id"] == "image_0015"
        assert search_data["results"][0]["exhibit_label"] == "Exhibit C"

        # Every returned image URL must resolve to HTTP 200
        for img in search_data["results"]:
            img_file_resp = client.get(img["image_url"])
            assert img_file_resp.status_code == 200
            assert img_file_resp.headers["content-type"].startswith("image/")

        with patch(
            "app.services.rag_service.generate_grounded_answer",
            return_value="Here is Exhibit B from Page 9 showing the Wellhead Compressor.",
        ):
            chat_resp = client.post(
                f"/api/documents/{TGD9_DOCUMENT_ID}/chat",
                json={"query": "Show me the wellhead compressor image.", "top_k": 5},
            )
            assert chat_resp.status_code == 200
            chat_data = chat_resp.json()
            assert chat_data["tables"] == []
            assert {item["image_id"] for item in chat_data["images"]} == {"image_0011", "image_0012"}
            assert all(src["content_type"] == "image" for src in chat_data["sources"])
            for item in chat_data["images"]:
                assert client.get(item["image_url"]).status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_6_table_and_text_queries_remain_intact():
    settings = _require_tgd9()
    assert is_image_request_query("Show me Table 9.2.") is False
    assert is_image_request_query("What is casinghead gas?") is False

    tbl_res = retrieve_tables_for_query(TGD9_DOCUMENT_ID, "Show me Table 9.2.", settings)
    assert tbl_res.is_table_query is True
    assert len(tbl_res.tables) == 1
    assert tbl_res.tables[0].table_number == "Table 9.2"
