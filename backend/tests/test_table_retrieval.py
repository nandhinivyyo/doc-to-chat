from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import app
from app.schemas.rag import RagChatRequest
from app.schemas.search import SemanticSearchResponse, SemanticSearchResult
from app.services.rag_service import (
    OUT_OF_DOCUMENT_REFUSAL_MESSAGE,
    answer_document_question,
)
from app.services.table_retriever import (
    is_table_request_query,
    retrieve_tables_for_query,
)

TGD9_DOCUMENT_ID = "2017_OGMP-TGD9-Casinghead-venting_CCAC_662883b9"


def _require_tgd9() -> Settings:
    settings = get_settings()
    if not (settings.extracted_storage_path / "classified" / f"{TGD9_DOCUMENT_ID}.json").is_file():
        pytest.skip("TGD9 classified JSON not present in workspace.")
    return settings


def test_1_tgd9_exact_table_9_1_retrieval():
    settings = _require_tgd9()
    result = retrieve_tables_for_query(TGD9_DOCUMENT_ID, "Show me Table 9.1.", settings)

    assert result.is_table_query is True
    assert result.missing_explicit_number is None
    assert len(result.tables) == 1

    tbl = result.tables[0]
    assert tbl.table_id == "table_0001"
    assert tbl.table_number == "Table 9.1"
    assert tbl.caption == "Table 9.1: Configurations for Casinghead Gas Venting"
    assert tbl.page_number == 2
    assert tbl.section_heading == "Description of Source"
    assert tbl.headers == ["Configuration", "Mitigated or Unmitigated"]
    assert len(tbl.rows) == 4
    assert any("Expected emissions levels" in note for note in tbl.footnotes)


def test_2_tgd9_exact_table_9_2_values_and_footnotes():
    settings = _require_tgd9()
    result = retrieve_tables_for_query(TGD9_DOCUMENT_ID, "Show me Table 9.2.", settings)

    assert result.is_table_query is True
    assert len(result.tables) == 1

    tbl = result.tables[0]
    assert tbl.table_id == "table_0002"
    assert tbl.table_number == "Table 9.2"
    assert tbl.caption == (
        "Table 9.2: Project Costs and Savings for Casinghead Vent Gas Recovery with a Compressor (Example Scenario)"
    )
    assert tbl.page_number == 6
    assert "Mitigation Option A" in (tbl.section_heading or "")
    assert tbl.headers == ["Project Component", "Implementation Costs", "Annual Costs"]
    assert tbl.rows == [
        ["Capital CostA", "$12,500", "–"],
        ["Installation CostsB", "$18,750", "–"],
        ["O&M Costs (Electricity)C", "–", "$7,350"],
        ["Gas SavingsD", "–", "-$104,800"],
        ["Total", "$31,250", "-$97,450"],
    ]
    joined_notes = " ".join(tbl.footnotes)
    assert "30-HP electric rotary compressor" in joined_notes
    assert "1.5 times equipment cost" in joined_notes
    assert "O&M = engine horsepower" in joined_notes
    assert "$3/Mcf gas value" in joined_notes


def test_3_and_4_caption_and_section_table_retrieval():
    settings = _require_tgd9()

    for q in (
        "Show me the Project Costs and Savings table.",
        "Give me the table for Project Costs and Savings for Casinghead Vent Gas Recovery with a Compressor.",
        "Retrieve the table under Mitigation Option A.",
        "Show me the table below the mitigation options section.",
    ):
        res = retrieve_tables_for_query(TGD9_DOCUMENT_ID, q, settings)
        assert res.is_table_query is True
        assert len(res.tables) >= 1
        assert res.tables[0].table_id == "table_0002"
        assert res.tables[0].table_number == "Table 9.2"


def test_5_nonexistent_table_number_returns_grounded_refusal():
    settings = _require_tgd9()
    with patch("app.services.rag_service.generate_grounded_answer") as mock_gemini:
        resp = answer_document_question(
            document_id=TGD9_DOCUMENT_ID,
            request=RagChatRequest(query="Show me Table 99.9.", top_k=5),
            settings=settings,
        )

    mock_gemini.assert_not_called()
    assert resp.answer == OUT_OF_DOCUMENT_REFUSAL_MESSAGE
    assert resp.tables == []
    assert resp.sources == []
    assert resp.retrieved_chunks == 0


def test_6_normal_text_question_preserves_existing_rag_pipeline():
    assert is_table_request_query("What is casinghead gas?") is False
    assert is_table_request_query("Who is the CEO of Microsoft?") is False

    fake_search = SemanticSearchResponse(
        query="What is casinghead gas?",
        top_k=5,
        document_id=TGD9_DOCUMENT_ID,
        model="sentence-transformers/all-MiniLM-L6-v2",
        searched_stores=["sliding_window"],
        total_candidates=1,
        results=[
            SemanticSearchResult(
                rank=1,
                score=0.7572,
                chunk_id="sliding_window_chunk_007",
                document_id=TGD9_DOCUMENT_ID,
                content_type="text",
                chunking_method="sliding_window",
                page=1,
                section_heading="Introduction",
                text="Casinghead gas collects in the annular space between the casing and tubing.",
            )
        ],
    )
    settings = Settings(gemini_api_key="unit-test-key", gemini_model="gemini-3.5-flash-lite")

    with (
        patch("app.services.rag_service.search_document", return_value=fake_search),
        patch(
            "app.services.rag_service.generate_grounded_answer",
            return_value="Casinghead gas collects in the annular space (Page 1).",
        ),
    ):
        resp = answer_document_question(
            document_id=TGD9_DOCUMENT_ID,
            request=RagChatRequest(query="What is casinghead gas?", top_k=5),
            settings=settings,
        )

    assert resp.tables == []
    assert "annular space" in resp.answer
    assert len(resp.sources) == 1


def test_7_chat_api_returns_complete_structured_table_payload():
    settings = _require_tgd9()
    app.dependency_overrides[get_settings] = lambda: Settings(
        gemini_api_key="unit-test-key",
        gemini_model="gemini-3.5-flash-lite",
        extracted_data_dir=str(settings.extracted_storage_path),
        chunk_outputs_dir=str(settings.chunk_outputs_path),
        vector_store_dir=str(settings.vector_store_path),
    )
    try:
        with patch(
            "app.services.rag_service.generate_grounded_answer",
            return_value="Here is Table 9.2 from Page 6 summarizing project costs and savings.",
        ):
            client = TestClient(app)
            http_resp = client.post(
                f"/api/documents/{TGD9_DOCUMENT_ID}/chat",
                json={"query": "Show me Table 9.2.", "top_k": 5},
            )
            assert http_resp.status_code == 200
            data = http_resp.json()
            assert data["answer"].startswith("Here is Table 9.2")
            assert len(data["tables"]) == 1
            assert data["tables"][0]["table_number"] == "Table 9.2"
            assert data["tables"][0]["page_number"] == 6
            assert data["tables"][0]["headers"] == ["Project Component", "Implementation Costs", "Annual Costs"]
            assert len(data["tables"][0]["rows"]) == 5
            assert len(data["tables"][0]["footnotes"]) >= 4
            assert len(data["sources"]) == 1
            assert data["sources"][0]["content_type"] == "table"

            missing_doc = client.post(
                "/api/documents/non_existent_doc_999/chat",
                json={"query": "Show me Table 9.2.", "top_k": 5},
            )
            assert missing_doc.status_code == 404
    finally:
        app.dependency_overrides.clear()
