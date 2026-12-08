import hashlib
import json
import shutil
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.chunking.image_chunker import create_image_chunks
from app.classification.spatial_enricher import (
    enrich_images_with_spatial_metadata,
    enrich_tables_with_spatial_metadata,
)
from app.classification.storage import load_classified_document
from app.core.config import Settings, get_settings
from app.main import app
from app.schemas.classification import (
    ClassificationStats,
    ClassifiedDocumentResponse,
    ClassifiedImageItem,
    ClassifiedTableItem,
    ClassifiedTextItem,
)
from app.schemas.rag import RagChatRequest
from app.schemas.search import SemanticSearchRequest, SemanticSearchResponse, SemanticSearchResult
from app.services.document_outline import (
    generate_document_outline,
    get_outline_file_path,
    load_document_outline,
    regenerate_document_metadata_and_outline,
)
from app.services.rag_service import answer_document_question

TGD9_DOCUMENT_ID = "2017_OGMP-TGD9-Casinghead-venting_CCAC_662883b9"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_1_image_to_caption_spatial_matching(tmp_path: Path):
    img_dir = tmp_path / "images" / "doc_spatial"
    img_dir.mkdir(parents=True, exist_ok=True)
    for name in ("top.png", "bottom.png"):
        Image.new("RGB", (200, 150), color=(40, 80, 120)).save(img_dir / name)

    texts = [
        ClassifiedTextItem(
            content_id="t1",
            document_id="doc_spatial",
            document_name="sample.pdf",
            page=1,
            text="Figure 1: Compressor Skid Layout",
            bbox=[100.0, 80.0, 420.0, 96.0],
            section_heading="Section 1: Equipment",
        ),
        ClassifiedTextItem(
            content_id="t2",
            document_id="doc_spatial",
            document_name="sample.pdf",
            page=1,
            text="Figure 2: Flare Stack Assembly",
            bbox=[100.0, 350.0, 420.0, 366.0],
            section_heading="Section 2: Flare",
        ),
    ]
    images = [
        ClassifiedImageItem(
            image_id="img_top",
            content_id="img_top",
            document_id="doc_spatial",
            document_name="sample.pdf",
            page=1,
            image_path="images/doc_spatial/top.png",
            image_url="/api/documents/doc_spatial/images/top.png",
            image_format="png",
            width=200,
            height=150,
            bbox=[110.0, 110.0, 310.0, 260.0],
        ),
        ClassifiedImageItem(
            image_id="img_bottom",
            content_id="img_bottom",
            document_id="doc_spatial",
            document_name="sample.pdf",
            page=1,
            image_path="images/doc_spatial/bottom.png",
            image_url="/api/documents/doc_spatial/images/bottom.png",
            image_format="png",
            width=200,
            height=150,
            bbox=[110.0, 380.0, 310.0, 530.0],
        ),
    ]

    enriched = enrich_images_with_spatial_metadata(images, texts, extracted_root=tmp_path)
    assert enriched[0].exhibit_label == "Figure 1"
    assert enriched[0].caption == "Figure 1: Compressor Skid Layout"
    assert enriched[0].section_heading == "Section 1: Equipment"

    assert enriched[1].exhibit_label == "Figure 2"
    assert enriched[1].caption == "Figure 2: Flare Stack Assembly"
    assert enriched[1].section_heading == "Section 2: Flare"


def test_2_tgd9_exhibit_abc_associations():
    settings = get_settings()
    try:
        classified = load_classified_document(settings.extracted_storage_path, TGD9_DOCUMENT_ID)
    except FileNotFoundError:
        pytest.skip("TGD9 classified JSON not present in workspace.")

    enriched_imgs = enrich_images_with_spatial_metadata(
        classified.images,
        classified.text,
        extracted_root=settings.extracted_storage_path,
    )
    by_id = {img.image_id: img for img in enriched_imgs}

    assert by_id["image_0010"].page == 9
    assert by_id["image_0010"].exhibit_label == "Exhibit A"
    assert by_id["image_0013"].page == 9
    assert by_id["image_0013"].exhibit_label == "Exhibit A"

    assert by_id["image_0011"].page == 9
    assert by_id["image_0011"].exhibit_label == "Exhibit B"
    assert "Wellhead Compressor" in (by_id["image_0011"].caption or "")
    assert by_id["image_0012"].page == 9
    assert by_id["image_0012"].exhibit_label == "Exhibit B"

    assert by_id["image_0015"].page == 10
    assert by_id["image_0015"].exhibit_label == "Exhibit C"
    assert "Flare" in (by_id["image_0015"].caption or "")


def test_3_decorative_image_exclusion(tmp_path: Path):
    img_dir = tmp_path / "images" / "doc_dec"
    img_dir.mkdir(parents=True, exist_ok=True)
    for name in ("logo.png", "photo.png"):
        Image.new("RGB", (180, 120), color=(20, 40, 60)).save(img_dir / name)

    texts = [
        ClassifiedTextItem(
            content_id="t1",
            document_id="doc_dec",
            document_name="dec.pdf",
            page=1,
            text="Exhibit 1: Wellhead Setup",
            bbox=[100.0, 180.0, 350.0, 195.0],
            section_heading="Exhibits",
        )
    ]
    images = [
        ClassifiedImageItem(
            image_id="logo_001",
            content_id="logo_001",
            document_id="doc_dec",
            document_name="dec.pdf",
            page=1,
            image_path="images/doc_dec/logo.png",
            image_url="/api/documents/doc_dec/images/logo.png",
            image_format="png",
            width=180,
            height=120,
            bbox=[50.0, 30.0, 150.0, 70.0],
            is_decorative=True,
        ),
        ClassifiedImageItem(
            image_id="photo_001",
            content_id="photo_001",
            document_id="doc_dec",
            document_name="dec.pdf",
            page=1,
            image_path="images/doc_dec/photo.png",
            image_url="/api/documents/doc_dec/images/photo.png",
            image_format="png",
            width=180,
            height=120,
            bbox=[100.0, 210.0, 280.0, 330.0],
            is_decorative=False,
        ),
    ]

    enriched = enrich_images_with_spatial_metadata(images, texts, extracted_root=tmp_path)
    assert enriched[0].is_decorative is True
    assert enriched[0].caption is None
    assert enriched[0].exhibit_label is None

    chunks, _ = create_image_chunks(enriched, texts, tmp_path, "doc_dec", "dec.pdf")
    assert len(chunks) == 1
    assert chunks[0].metadata["image_id"] == "photo_001"

    classified_doc = ClassifiedDocumentResponse(
        document_id="doc_dec",
        document_name="dec.pdf",
        total_pages=1,
        created_at="2026-12-05T10:00:00Z",
        stats=ClassificationStats(
            raw_text_items=1,
            classified_text_items=1,
            clean_text_items=1,
            boilerplate_text_items=0,
            removed_table_duplicates=0,
            raw_tables=0,
            classified_tables=0,
            refined_tables_count=0,
            raw_images=2,
            classified_images=2,
            content_images=1,
            decorative_images=1,
        ),
        text=texts,
        tables=[],
        images=enriched,
    )
    outline = generate_document_outline(classified_doc)
    assert len(outline.image_inventory) == 1
    assert outline.image_inventory[0].image_id == "photo_001"


def test_4_5_6_table_number_multiline_caption_and_section():
    texts = [
        ClassifiedTextItem(
            content_id="t1",
            document_id="doc_tbl",
            document_name="tbl.pdf",
            page=6,
            text="Table 9.2: Project Costs and Savings for Casinghead Vent Gas Recovery with a Compressor (Example",
            bbox=[78.0, 172.0, 535.0, 183.0],
            section_heading="Mitigation Option A – Compressors",
        ),
        ClassifiedTextItem(
            content_id="t2",
            document_id="doc_tbl",
            document_name="tbl.pdf",
            page=6,
            text="Scenario)",
            bbox=[284.0, 185.5, 330.0, 196.8],
            section_heading="Mitigation Option A – Compressors",
        ),
    ]
    raw_table = ClassifiedTableItem(
        table_id="table_0002",
        content_id="table_0002",
        document_id="doc_tbl",
        document_name="tbl.pdf",
        page=6,
        headers=["Project Component", "Implementation Costs"],
        rows=[["Capital Cost", "$12,500"], ["Total", "$31,250"]],
        structured_data=[
            {"Project Component": "Capital Cost", "Implementation Costs": "$12,500"},
            {"Project Component": "Total", "Implementation Costs": "$31,250"},
        ],
        markdown="| Project Component | Implementation Costs |\n| --- | --- |\n| Capital Cost | $12,500 |",
        bbox=[72.0, 197.4, 551.0, 316.9],
        extraction_method="pdfplumber",
    )

    enriched = enrich_tables_with_spatial_metadata([raw_table], texts)
    tbl = enriched[0]
    assert tbl.table_number == "Table 9.2"
    assert tbl.caption == (
        "Table 9.2: Project Costs and Savings for Casinghead Vent Gas Recovery with a Compressor (Example Scenario)"
    )
    assert tbl.section_heading == "Mitigation Option A – Compressors"
    assert tbl.headers == ["Project Component", "Implementation Costs"]
    assert tbl.rows == [["Capital Cost", "$12,500"], ["Total", "$31,250"]]
    assert tbl.page == 6
    assert tbl.bbox == [72.0, 197.4, 551.0, 316.9]


def test_7_document_outline_generation():
    texts = [
        ClassifiedTextItem(
            content_id="t1",
            document_id="doc_out",
            document_name="sample.pdf",
            page=1,
            text="TECHNICAL GUIDANCE DOC",
            section_heading="TECHNICAL GUIDANCE DOC",
            bbox=[72.0, 80.0, 400.0, 96.0],
        ),
        ClassifiedTextItem(
            content_id="t2",
            document_id="doc_out",
            document_name="sample.pdf",
            page=1,
            text="Page 1 of 2",
            is_boilerplate=True,
            bbox=[480.0, 750.0, 540.0, 760.0],
        ),
        ClassifiedTextItem(
            content_id="t3",
            document_id="doc_out",
            document_name="sample.pdf",
            page=1,
            text="Introduction This guide covers methane emission mitigation options.",
            section_heading="Introduction",
            bbox=[72.0, 120.0, 520.0, 150.0],
        ),
        ClassifiedTextItem(
            content_id="t4",
            document_id="doc_out",
            document_name="sample.pdf",
            page=2,
            text="Mitigation Option A uses vapor recovery units to capture gas.",
            section_heading="Mitigation Option A",
            bbox=[72.0, 100.0, 520.0, 130.0],
        ),
    ]
    tables = [
        ClassifiedTableItem(
            table_id="table_0001",
            content_id="table_0001",
            document_id="doc_out",
            document_name="sample.pdf",
            page=2,
            headers=["Option", "Cost"],
            rows=[["Option A", "$31,250"]],
            table_number="Table 1",
            caption="Table 1: Cost Summary",
            section_heading="Mitigation Option A",
        )
    ]
    images = [
        ClassifiedImageItem(
            image_id="image_0001",
            content_id="image_0001",
            document_id="doc_out",
            document_name="sample.pdf",
            page=1,
            image_path="images/doc_out/logo.png",
            image_url="/api/documents/doc_out/images/logo.png",
            image_format="png",
            width=80,
            height=40,
            is_decorative=True,
        ),
        ClassifiedImageItem(
            image_id="image_0002",
            content_id="image_0002",
            document_id="doc_out",
            document_name="sample.pdf",
            page=2,
            image_path="images/doc_out/fig1.png",
            image_url="/api/documents/doc_out/images/fig1.png",
            image_format="png",
            width=400,
            height=300,
            caption="Exhibit A – Compressor",
            exhibit_label="Exhibit A",
            section_heading="Mitigation Option A",
            is_decorative=False,
        ),
    ]

    classified = ClassifiedDocumentResponse(
        document_id="doc_out",
        document_name="sample.pdf",
        total_pages=2,
        created_at="2026-12-05T10:00:00Z",
        stats=ClassificationStats(
            raw_text_items=4,
            classified_text_items=4,
            clean_text_items=3,
            boilerplate_text_items=1,
            removed_table_duplicates=0,
            raw_tables=1,
            classified_tables=1,
            refined_tables_count=0,
            raw_images=2,
            classified_images=2,
            content_images=1,
            decorative_images=1,
        ),
        text=texts,
        tables=tables,
        images=images,
    )

    outline = generate_document_outline(classified)
    assert outline.document_id == "doc_out"
    assert outline.document_title == "TECHNICAL GUIDANCE DOC"
    assert outline.total_pages == 2
    assert len(outline.sections) == 2
    assert [s.section_heading for s in outline.sections] == ["Introduction", "Mitigation Option A"]
    assert all("Page 1 of 2" not in s.representative_text for s in outline.sections)
    assert len(outline.table_inventory) == 1
    assert outline.table_inventory[0].table_number == "Table 1"
    assert len(outline.image_inventory) == 1
    assert outline.image_inventory[0].image_id == "image_0002"
    assert outline.image_inventory[0].exhibit_label == "Exhibit A"


def test_8_missing_captions_and_missing_headings(tmp_path: Path):
    img_dir = tmp_path / "images" / "doc_bare"
    img_dir.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (200, 150), color=(90, 90, 90)).save(img_dir / "plain.png")

    texts = [
        ClassifiedTextItem(
            content_id="t1",
            document_id="doc_bare",
            document_name="bare.pdf",
            page=1,
            text="This document contains prose without headings or figure numbers.",
            bbox=[72.0, 100.0, 500.0, 120.0],
            section_heading=None,
        )
    ]
    tables = [
        ClassifiedTableItem(
            table_id="table_0001",
            content_id="table_0001",
            document_id="doc_bare",
            document_name="bare.pdf",
            page=1,
            headers=["Col A", "Col B"],
            rows=[["1", "2"]],
            bbox=[72.0, 150.0, 400.0, 220.0],
        )
    ]
    images = [
        ClassifiedImageItem(
            image_id="image_0001",
            content_id="image_0001",
            document_id="doc_bare",
            document_name="bare.pdf",
            page=1,
            image_path="images/doc_bare/plain.png",
            image_url="/api/documents/doc_bare/images/plain.png",
            image_format="png",
            width=200,
            height=150,
            bbox=[72.0, 260.0, 272.0, 410.0],
            is_decorative=False,
        )
    ]

    e_tables = enrich_tables_with_spatial_metadata(tables, texts)
    e_images = enrich_images_with_spatial_metadata(images, texts, extracted_root=tmp_path)

    assert e_tables[0].table_number is None
    assert e_tables[0].caption is None
    assert e_tables[0].section_heading is None

    assert e_images[0].caption is None
    assert e_images[0].exhibit_label is None
    assert e_images[0].section_heading is None


def test_9_existing_document_regeneration_preserves_raw_and_faiss(tmp_path: Path):
    settings = get_settings()
    src_classified = settings.extracted_storage_path / "classified" / f"{TGD9_DOCUMENT_ID}.json"
    src_chunks = settings.chunk_outputs_path / TGD9_DOCUMENT_ID
    src_vectors = settings.vector_store_path / TGD9_DOCUMENT_ID
    src_images = settings.extracted_storage_path / "images" / TGD9_DOCUMENT_ID
    if not (src_classified.is_file() and src_chunks.is_dir() and src_vectors.is_dir() and src_images.is_dir()):
        pytest.skip("TGD9 artifacts not present in workspace.")

    ext_root = tmp_path / "extracted"
    (ext_root / "classified").mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_classified, ext_root / "classified" / f"{TGD9_DOCUMENT_ID}.json")
    shutil.copytree(src_images, ext_root / "images" / TGD9_DOCUMENT_ID)

    chunks_root = tmp_path / "chunks"
    shutil.copytree(src_chunks, chunks_root / TGD9_DOCUMENT_ID)

    vec_root = tmp_path / "vectors"
    shutil.copytree(src_vectors, vec_root / TGD9_DOCUMENT_ID)

    # Snapshot hashes of raw images, text chunks, and FAISS indexes before regeneration
    fixed_hash_before = _sha256(chunks_root / TGD9_DOCUMENT_ID / "methods" / "fixed_size.json")
    faiss_hash_before = _sha256(vec_root / TGD9_DOCUMENT_ID / "fixed_size" / "index.faiss")
    raw_img_hash_before = _sha256(ext_root / "images" / TGD9_DOCUMENT_ID / "page_009_img_0010.jpeg")

    iso_settings = Settings(
        extracted_data_dir=str(ext_root),
        chunk_outputs_dir=str(chunks_root),
        vector_store_dir=str(vec_root),
    )
    outline = regenerate_document_metadata_and_outline(TGD9_DOCUMENT_ID, iso_settings)

    assert get_outline_file_path(ext_root, TGD9_DOCUMENT_ID).is_file()
    loaded_outline = load_document_outline(ext_root, TGD9_DOCUMENT_ID)
    assert loaded_outline.document_id == TGD9_DOCUMENT_ID
    assert len(loaded_outline.table_inventory) == 2
    assert loaded_outline.table_inventory[0].table_number == "Table 9.1"
    assert loaded_outline.table_inventory[1].table_number == "Table 9.2"
    assert "Example Scenario)" in (loaded_outline.table_inventory[1].caption or "")
    assert len(loaded_outline.image_inventory) == 5

    # Verify raw images, text chunks, and FAISS index hashes were untouched
    assert _sha256(chunks_root / TGD9_DOCUMENT_ID / "methods" / "fixed_size.json") == fixed_hash_before
    assert _sha256(vec_root / TGD9_DOCUMENT_ID / "fixed_size" / "index.faiss") == faiss_hash_before
    assert _sha256(ext_root / "images" / TGD9_DOCUMENT_ID / "page_009_img_0010.jpeg") == raw_img_hash_before

    # Verify outline API endpoint works
    app.dependency_overrides[get_settings] = lambda: iso_settings
    try:
        client = TestClient(app)
        resp = client.get(f"/api/documents/{TGD9_DOCUMENT_ID}/outline")
        assert resp.status_code == 200
        assert resp.json()["document_id"] == TGD9_DOCUMENT_ID
    finally:
        app.dependency_overrides.clear()


def test_10_existing_text_rag_regression():
    fake_results = [
        SemanticSearchResult(
            rank=1,
            score=0.7572,
            chunk_id="sliding_window_chunk_007",
            document_id=TGD9_DOCUMENT_ID,
            content_type="text",
            chunking_method="sliding_window",
            page=1,
            section_heading="Introduction",
            text="Casinghead gas is gas that collects in the annular space between the casing and tubing.",
        )
    ]
    fake_search = SemanticSearchResponse(
        query="What is casinghead gas?",
        top_k=5,
        document_id=TGD9_DOCUMENT_ID,
        model="sentence-transformers/all-MiniLM-L6-v2",
        searched_stores=["sliding_window"],
        total_candidates=1,
        results=fake_results,
    )
    settings = Settings(gemini_api_key="unit-test-key", gemini_model="gemini-3.5-flash-lite")
    with (
        patch("app.services.rag_service.search_document", return_value=fake_search),
        patch("app.services.rag_service.generate_grounded_answer", return_value="Casinghead gas collects in the annular space (Page 1)."),
    ):
        resp = answer_document_question(
            document_id=TGD9_DOCUMENT_ID,
            request=RagChatRequest(query="What is casinghead gas?", top_k=5),
            settings=settings,
        )
    assert "annular space" in resp.answer
    assert resp.retrieved_chunks == 1
    assert resp.sources[0].page == 1
