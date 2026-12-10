import io
import json
from pathlib import Path
from unittest.mock import patch

import pymupdf
from fastapi.testclient import TestClient
from PIL import Image

from app.core.config import Settings, get_settings
from app.main import app


def _build_technical_control_loop_pdf() -> bytes:
    """Build a multi-page technical PDF with prose, multi-page table, 2 vector diagrams, and tiny noise."""
    doc = pymupdf.open()

    # Page 1: Technical prose + 2 side-by-side vector diagrams (Exhibit A & Exhibit B) + tiny black noise box
    p1 = doc.new_page(width=612, height=792)
    p1.insert_text((50, 52), "Section 1: Pneumatic Controller Overview", fontsize=14)
    p1.insert_textbox(
        pymupdf.Rect(50, 72, 560, 145),
        (
            "Pneumatic control loops regulate gas wellhead pressure and flow automatically. "
            "In a continuous bleed throttling control loop, the pneumatic controller senses process "
            "measurement pressure and adjusts the valve actuator to throttle gas flow smoothly. "
        )
        * 2,
        fontsize=10.5,
    )

    # Tiny isolated black decorative box (noise artifact — must be filtered, not extracted as figure)
    tiny_noise = Image.new("RGB", (18, 18), color=(0, 0, 0))
    noise_buf = io.BytesIO()
    tiny_noise.save(noise_buf, format="PNG")
    p1.insert_image(pymupdf.Rect(540, 20, 558, 38), stream=noise_buf.getvalue())

    # Exhibit A caption & complete diagram (left column)
    p1.insert_text((50, 175), "Exhibit A: Continuous Bleed Throttling Control Loop", fontsize=11)
    # Multiple diagram shapes, boxes, and connecting arrows
    p1.draw_rect(pymupdf.Rect(50, 195, 130, 235))
    p1.insert_text((58, 218), "Regulator", fontsize=8.5)
    p1.draw_line((130, 215), (160, 215))
    p1.draw_rect(pymupdf.Rect(160, 195, 270, 235))
    p1.insert_text((166, 218), "Pneumatic controller", fontsize=8.5)
    p1.draw_line((215, 235), (215, 265))
    p1.draw_rect(pymupdf.Rect(160, 265, 270, 305))
    p1.insert_text((170, 288), "Valve actuator", fontsize=8.5)
    p1.draw_line((160, 285), (130, 285))
    p1.draw_rect(pymupdf.Rect(50, 265, 130, 305))
    p1.insert_text((55, 288), "Process measurement", fontsize=8.0)

    # Exhibit B caption & complete diagram (lower section, clearly separated by prose)
    p1.insert_textbox(
        pymupdf.Rect(50, 335, 560, 385),
        "Intermittent bleed controllers emit gas only when the actuator changes state, reducing steady-state bleed losses across field installations.",
        fontsize=10.5,
    )
    p1.insert_text((50, 410), "Exhibit B: Intermittent Bleed Control Loop", fontsize=11)
    p1.draw_rect(pymupdf.Rect(50, 430, 150, 470))
    p1.insert_text((62, 453), "Snap-acting relay", fontsize=8.5)
    p1.draw_line((150, 450), (190, 450))
    p1.draw_rect(pymupdf.Rect(190, 430, 290, 470))
    p1.insert_text((200, 453), "Shut-off valve", fontsize=8.5)

    # Page 2 & Page 3: Multi-page Table 2.1 spanning across pages with repeated header and empty cells
    def draw_table_grid(page, top_y: float, rows_data: list[list[str]]):
        xs = [50, 210, 390, 550]
        row_h = 26
        ys = [top_y + i * row_h for i in range(len(rows_data) + 1)]
        for y in ys:
            page.draw_line((xs[0], y), (xs[-1], y))
        for x in xs:
            page.draw_line((x, ys[0]), (x, ys[-1]))
        for r_i, row in enumerate(rows_data):
            for c_i, val in enumerate(row):
                if val:
                    page.insert_text((xs[c_i] + 8, ys[r_i] + 17), val, fontsize=9.5)

    p2 = doc.new_page(width=612, height=792)
    p2.insert_text((50, 56), "Section 2: Equipment Costs", fontsize=14)
    p2.insert_text((50, 610), "Table 2.1: Pneumatic Controller Retrofit Costs", fontsize=11)
    draw_table_grid(
        p2,
        625,
        [
            ["Device Type", "Capital Cost", "Annual Savings"],
            ["Low-Bleed Relay", "$2,400", "$1,100"],
            ["Zero-Bleed Electric", "$5,800", ""],
        ],
    )

    p3 = doc.new_page(width=612, height=792)
    p3.insert_text((50, 48), "Table 2.1 (continued)", fontsize=10.5)
    draw_table_grid(
        p3,
        68,
        [
            ["Device Type", "Capital Cost", "Annual Savings"],
            ["Instrument Air Skid", "$14,000", "$6,200"],
        ],
    )

    raw = doc.tobytes()
    doc.close()
    return raw


def _build_second_technical_pdf() -> bytes:
    """Build a second distinct PDF about Storage Tank Vapor Recovery."""
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((50, 55), "Section 1: Storage Tank Vapor Recovery", fontsize=14)
    page.insert_textbox(
        pymupdf.Rect(50, 80, 560, 260),
        (
            "Floating roof storage tanks reduce flashing and breathing losses from crude oil. "
            "Thief hatches must remain properly sealed so hydrocarbon vapors do not escape to atmosphere. "
        )
        * 4,
        fontsize=10.5,
    )
    raw = doc.tobytes()
    doc.close()
    return raw


def test_end_to_end_ten_scenarios_multi_pdf_tables_and_parent_child_diagrams(tmp_path: Path):
    test_settings = Settings(
        data_pdf_dir=str(tmp_path / "pdfs"),
        extracted_data_dir=str(tmp_path / "extracted"),
        chunk_outputs_dir=str(tmp_path / "chunks"),
        vector_store_dir=str(tmp_path / "vector_store"),
        gemini_api_key="unit-test-key",
        gemini_model="gemini-3.5-flash-lite",
    )
    app.dependency_overrides[get_settings] = lambda: test_settings
    client = TestClient(app)

    try:
        pdf1_bytes = _build_technical_control_loop_pdf()
        pdf2_bytes = _build_second_technical_pdf()

        # Scenarios 1, 2, 9, 10: Upload PDF 1 + verify duplicate upload prevention
        up1 = client.post(
            "/api/documents/upload",
            files={"file": ("control_loops_guide.pdf", pdf1_bytes, "application/pdf")},
        )
        assert up1.status_code == 201
        doc1_id = up1.json()["document_id"]
        assert up1.json()["document"] == "control_loops_guide.pdf"

        dup = client.post(
            "/api/documents/upload",
            files={"file": ("control_loops_guide_copy.pdf", pdf1_bytes, "application/pdf")},
        )
        assert dup.status_code == 201
        assert dup.json()["document_id"] == doc1_id
        assert len(client.get("/api/documents").json()["documents"]) == 1

        # Upload second distinct PDF (Scenario 9)
        up2 = client.post(
            "/api/documents/upload",
            files={"file": ("storage_tanks_guide.pdf", pdf2_bytes, "application/pdf")},
        )
        assert up2.status_code == 201
        doc2_id = up2.json()["document_id"]
        assert doc2_id != doc1_id
        assert len(client.get("/api/documents").json()["documents"]) == 2

        # Verify PDF 1 & PDF 2 both evaluated 8 methods and auto-selected individually
        for d_id in (doc1_id, doc2_id):
            ev = client.get(f"/api/documents/{d_id}/chunking/evaluation").json()
            sel = client.get(f"/api/documents/{d_id}/chunking/selection").json()
            assert len(ev["methods"]) == 8
            assert sel["has_selection"] is True
            assert sel["selected_method"] == ev["recommendation"]["recommended_method"]
            assert sel["active_index_vector_count"] > 0

        # Scenario 3 & 8: Multi-page Table 2.1 merged cleanly with aligned empty cell + headers preserved
        tbl_chunks = client.get(f"/api/documents/{doc1_id}/chunks/tables").json()["tables"]
        assert len(tbl_chunks) == 1
        t_meta = tbl_chunks[0]["metadata"]
        assert t_meta["table_number"] == "Table 2.1"
        assert t_meta["page_range"] == "Pages 2–3"
        assert t_meta["headers"] == ["Device Type", "Capital Cost", "Annual Savings"]
        assert t_meta["rows"] == [
            ["Low-Bleed Relay", "$2,400", "$1,100"],
            ["Zero-Bleed Electric", "$5,800", ""],
            ["Instrument Air Skid", "$14,000", "$6,200"],
        ]

        # Scenarios 4, 5, 6: Complete diagrams grouped into 2 parent figures (tiny black noise excluded)
        img_chunks = client.get(f"/api/documents/{doc1_id}/chunks/images").json()["images"]
        assert len(img_chunks) == 2
        labels_by_img = {c["metadata"]["exhibit_label"]: c for c in img_chunks}
        assert "Exhibit A" in labels_by_img
        assert "Exhibit B" in labels_by_img

        ex_a_meta = labels_by_img["Exhibit A"]["metadata"]
        assert ex_a_meta["is_composite_diagram"] is True
        assert any("pneumatic controller" in lbl.lower() for lbl in ex_a_meta["component_labels"])
        assert any("regulator" in lbl.lower() for lbl in ex_a_meta["component_labels"])

        ex_b_meta = labels_by_img["Exhibit B"]["metadata"]
        assert ex_b_meta["is_composite_diagram"] is True
        assert any("shut-off valve" in lbl.lower() for lbl in ex_b_meta["component_labels"])

        # Scenario 7: Component question retrieves complete parent Exhibit A diagram (parent-child)
        with patch(
            "app.services.rag_service.generate_grounded_answer",
            return_value="The pneumatic controller senses pressure and adjusts the valve actuator in the Continuous Bleed Throttling Control Loop (Page 1).",
        ):
            diag_chat = client.post(
                f"/api/documents/{doc1_id}/chat",
                json={"query": "What is the function of the pneumatic controller in this diagram?", "top_k": 5},
            )
        assert diag_chat.status_code == 200
        d_body = diag_chat.json()
        assert len(d_body["images"]) == 1
        assert d_body["images"][0]["exhibit_label"] == "Exhibit A"
        assert any("pneumatic controller" in c.lower() for c in d_body["images"][0]["component_labels"])
        assert client.get(d_body["images"][0]["image_url"]).status_code == 200

        # Scenario 8: Table question returns complete merged table + headers + page range
        with patch(
            "app.services.rag_service.generate_grounded_answer",
            return_value="Table 2.1 lists equipment retrofit costs and annual savings across Pages 2–3.",
        ):
            tbl_chat = client.post(
                f"/api/documents/{doc1_id}/chat",
                json={"query": "Show me Table 2.1 for pneumatic controller retrofit costs.", "top_k": 5},
            )
        assert tbl_chat.status_code == 200
        t_body = tbl_chat.json()
        assert len(t_body["tables"]) == 1
        assert t_body["tables"][0]["table_number"] == "Table 2.1"
        assert t_body["tables"][0]["page_range"] == "Pages 2–3"
        assert len(t_body["tables"][0]["rows"]) == 3

        # Scenario 8b: Row/value query WITHOUT the word "table" also retrieves complete merged table
        with patch(
            "app.services.rag_service.generate_grounded_answer",
            return_value="The Instrument Air Skid saves $6,200 annually with a capital cost of $14,000 (Pages 2–3).",
        ):
            row_chat = client.post(
                f"/api/documents/{doc1_id}/chat",
                json={"query": "What is the annual savings for Instrument Air Skid?", "top_k": 5},
            )
        assert row_chat.status_code == 200
        r_body = row_chat.json()
        assert len(r_body["tables"]) == 1
        assert r_body["tables"][0]["table_number"] == "Table 2.1"
        assert r_body["tables"][0]["page_range"] == "Pages 2–3"
        assert len(r_body["tables"][0]["rows"]) == 3

        # Scenario 9: Cross-document RAG across both uploaded PDFs preserves source filenames & pages
        with patch(
            "app.services.rag_service.generate_grounded_answer",
            return_value="Thief hatches must remain sealed to prevent hydrocarbon vapors escaping from storage tanks (Page 1).",
        ):
            multi_chat = client.post(
                "/api/documents/chat",
                json={"query": "How do thief hatches prevent vapor escape in storage tanks?", "top_k": 5},
            )
        assert multi_chat.status_code == 200
        m_body = multi_chat.json()
        assert len(m_body["sources"]) >= 1
        assert any(s.get("document_name") == "storage_tanks_guide.pdf" for s in m_body["sources"])
    finally:
        app.dependency_overrides.clear()


def test_multipage_table_merges_across_intervening_explanatory_paragraph():
    from app.classification.table_refiner import merge_multipage_tables
    from app.schemas.classification import ClassifiedTableItem

    # Mid-page table on Page 5 (ends at y=360 because an explanatory paragraph follows before page break)
    part1 = ClassifiedTableItem(
        content_id="c_t5_1",
        document_id="doc_test",
        document_name="test.pdf",
        table_id="t5_1",
        page=5,
        table_number="Table 1",
        caption="Table 1: Equipment Retrofit Economics",
        section_heading="3. Economic Summary",
        headers=["Option", "CapEx", "Annual Savings"],
        rows=[
            ["Low-Bleed Relay", "$2,400", "$1,100"],
            ["Zero-Bleed Valve", "$5,800", ""],
        ],
        bbox=[72.0, 210.0, 520.0, 360.0],
        pages=[5],
        page_range="Page 5",
    )
    # Continuation on Page 6 WITHOUT repeated headers
    part2_no_hdr = ClassifiedTableItem(
        content_id="c_t6_1",
        document_id="doc_test",
        document_name="test.pdf",
        table_id="t6_1",
        page=6,
        section_heading="3. Economic Summary",
        headers=["Instrument Air Skid", "$14,000", "$6,200"],
        rows=[["Solar Controller", "$4,500", "$2,100"]],
        bbox=[74.0, 140.0, 518.0, 240.0],
        pages=[6],
        page_range="Page 6",
    )

    merged = merge_multipage_tables([part1, part2_no_hdr])
    assert len(merged) == 1
    assert merged[0].page_range == "Pages 5–6"
    assert merged[0].pages == [5, 6]
    assert merged[0].headers == ["Option", "CapEx", "Annual Savings"]
    assert merged[0].rows == [
        ["Low-Bleed Relay", "$2,400", "$1,100"],
        ["Zero-Bleed Valve", "$5,800", ""],
        ["Instrument Air Skid", "$14,000", "$6,200"],
        ["Solar Controller", "$4,500", "$2,100"],
    ]

    # Also verify repeated-header continuation on Page 6 does not duplicate header row
    part2_repeated = ClassifiedTableItem(
        content_id="c_t6_2",
        document_id="doc_test",
        document_name="test.pdf",
        table_id="t6_2",
        page=6,
        caption="Table 1 (Continued)",
        section_heading="3. Economic Summary",
        headers=["Option", "CapEx", "Annual Savings"],
        rows=[["Instrument Air Skid", "$14,000", "$6,200"]],
        bbox=[74.0, 140.0, 518.0, 210.0],
        pages=[6],
        page_range="Page 6",
    )
    merged_rep = merge_multipage_tables([part1, part2_repeated])
    assert len(merged_rep) == 1
    assert len(merged_rep[0].rows) == 3
    assert merged_rep[0].rows[2] == ["Instrument Air Skid", "$14,000", "$6,200"]


def test_unrelated_consecutive_tables_are_not_merged():
    from app.classification.table_refiner import merge_multipage_tables
    from app.schemas.classification import ClassifiedTableItem

    t1 = ClassifiedTableItem(
        content_id="c_t5_1",
        document_id="doc_test",
        document_name="test.pdf",
        table_id="t5_1",
        page=5,
        table_number="Table 1",
        caption="Table 1: Equipment CapEx",
        section_heading="3. Economic Summary",
        headers=["Component", "Quantity", "Cost"],
        rows=[["Pump A", "2", "$5,000"]],
        bbox=[72.0, 420.0, 520.0, 540.0],
        pages=[5],
        page_range="Page 5",
    )
    t2 = ClassifiedTableItem(
        content_id="c_t6_1",
        document_id="doc_test",
        document_name="test.pdf",
        table_id="t6_1",
        page=6,
        table_number="Table 2",
        caption="Table 2: Safety Inspection Schedule",
        section_heading="4. Maintenance Plan",
        headers=["Task", "Frequency", "Owner"],
        rows=[["Valve Check", "Monthly", "Field Ops"]],
        bbox=[72.0, 120.0, 520.0, 240.0],
        pages=[6],
        page_range="Page 6",
    )

    result = merge_multipage_tables([t1, t2])
    assert len(result) == 2
    assert result[0].table_number == "Table 1"
    assert result[1].table_number == "Table 2"


def test_solid_black_and_smask_images_filtered_and_composited(tmp_path):
    import io
    import numpy as np
    from PIL import Image, ImageDraw
    import pymupdf
    from app.extraction.image_extractor import (
        _is_low_variance_tiny_artifact,
        extract_page_images,
    )

    # 1. Larger solid-black 150x60 box must be rejected by _is_low_variance_tiny_artifact
    solid_black = Image.new("RGB", (150, 60), (0, 0, 0))
    assert _is_low_variance_tiny_artifact(solid_black) is True

    # 2. PDF containing a standalone RGBA image with black pixels + transparent alpha + genuine diagram
    pdf_path = tmp_path / "smask_test.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)

    # Transparent PNG (black lines + white/transparent background -> PDF stores RGB + SMask)
    rgba = Image.new("RGBA", (180, 120), (0, 0, 0, 0))
    draw = ImageDraw.Draw(rgba)
    draw.rectangle([20, 20, 160, 100], outline=(0, 0, 0, 255), width=4)
    draw.line([20, 60, 160, 60], fill=(34, 97, 146, 255), width=4)
    buf = io.BytesIO()
    rgba.save(buf, format="PNG")
    page.insert_image(pymupdf.Rect(100, 100, 280, 220), stream=buf.getvalue())

    # Solid black opaque rectangle image (>64px wide)
    blk = Image.new("RGB", (160, 50), (0, 0, 0))
    blk_buf = io.BytesIO()
    blk.save(blk_buf, format="PNG")
    page.insert_image(pymupdf.Rect(100, 320, 260, 370), stream=blk_buf.getvalue())
    doc.save(str(pdf_path))
    doc.close()

    doc2 = pymupdf.open(str(pdf_path))
    out_dir = tmp_path / "out_imgs"
    items, _ = extract_page_images(doc2, doc2[0], "doc_smask", "smask_test.pdf", 1, out_dir)
    doc2.close()

    # Solid black image must be excluded; SMask diagram must render on bright background (never solid black)
    assert len(items) == 1
    saved = Image.open(out_dir / items[0].file_name).convert("RGB")
    arr = np.array(saved)
    assert float(np.mean(arr)) > 180.0
    assert float(np.mean(np.max(arr, axis=2) < 40)) < 0.25


def test_pua_bullet_normalization_and_completeness_guard():
    from unittest.mock import patch
    from app.classification.table_refiner import refine_tables
    from app.schemas.document import TableItem

    raw_tbl = TableItem(
        content_id="table_0001",
        document="appendix.pdf",
        page=3,
        row_count=3,
        col_count=2,
        headers=["Source", "Equipment"],
        rows=[
            ["Pneumatic controllers", "\uf0b7 Optical leak Imaging"],
            ["Fugitive leaks", "\uf0b7 Soap Bubble Screening"],
        ],
        data=[
            ["Source", "Equipment"],
            ["Pneumatic controllers", "\uf0b7 Optical leak Imaging"],
            ["Fugitive leaks", "\uf0b7 Soap Bubble Screening"],
        ],
        markdown="",
        extractor="pymupdf",
        bbox=[72.0, 467.0, 552.0, 690.0],
    )
    # Even if pdfplumber drops row 3 (returns only 2 rows), completeness guard retains all 3 rows
    truncated_plumber = {
        3: [
            (
                [["Source", "Equipment"], ["Pneumatic controllers", "\uf0b7 Optical leak Imaging"]],
                [72.0, 467.0, 552.0, 579.0],
            )
        ]
    }
    with patch(
        "app.classification.table_refiner._extract_plumber_candidates_by_page",
        return_value=truncated_plumber,
    ):
        classified, _ = refine_tables([raw_tbl], "doc_app", "appendix.pdf", pdf_path=None)

    assert len(classified) == 1
    assert len(classified[0].rows) == 2
    assert "\uf0b7" not in classified[0].rows[0][1]
    assert "• Optical leak Imaging" == classified[0].rows[0][1]
    assert classified[0].rows[1][0] == "Fugitive leaks"


def test_specific_image_query_ignores_unrelated_table_xrefs():
    from datetime import datetime, timezone
    from unittest.mock import patch
    from app.core.config import Settings
    from app.schemas.classification import (
        ClassificationStats,
        ClassifiedDocumentResponse,
        ClassifiedImageItem,
        ClassifiedTableItem,
    )
    from app.services.image_retriever import retrieve_images_for_query

    img_a = ClassifiedImageItem(
        content_id="image_0014",
        document_id="doc_app_test",
        document_name="appendix.pdf",
        image_id="image_0014",
        file_name="p14.png",
        image_path="images/doc_app_test/p14.png",
        image_url="/api/documents/doc_app_test/images/p14.png",
        page=14,
        width=800,
        height=600,
        image_format="png",
        bbox=[40.0, 120.0, 540.0, 600.0],
        exhibit_label="Exhibit A",
        caption="Exhibit A - Optical Gas Imaging Camera",
        section_heading="Exhibit A - Optical Gas Imaging Camera",
    )
    img_b = ClassifiedImageItem(
        content_id="image_0016",
        document_id="doc_app_test",
        document_name="appendix.pdf",
        image_id="image_0016",
        file_name="p15.png",
        image_path="images/doc_app_test/p15.png",
        image_url="/api/documents/doc_app_test/images/p15.png",
        page=15,
        width=800,
        height=600,
        image_format="png",
        bbox=[40.0, 120.0, 540.0, 600.0],
        exhibit_label="Exhibit B",
        caption="Exhibit B - Laser Leak Detector",
        section_heading="Exhibit B - Laser Leak Detector",
    )
    summary_table = ClassifiedTableItem(
        content_id="table_0001",
        document_id="doc_app_test",
        document_name="appendix.pdf",
        table_id="table_0001",
        page=3,
        headers=["Source", "Detection", "Quantification"],
        rows=[["Pneumatic controllers", "• Optical leak Imaging Exhibit A • Laser leak detector Exhibit B", "Vent Bag Exhibit F"]],
        pages=[3],
        page_range="Page 3",
    )
    mock_cls = ClassifiedDocumentResponse(
        document_id="doc_app_test",
        document_name="appendix.pdf",
        total_pages=20,
        created_at=datetime.now(timezone.utc),
        stats=ClassificationStats(
            raw_text_items=0,
            classified_text_items=0,
            clean_text_items=0,
            boilerplate_text_items=0,
            removed_table_duplicates=0,
            raw_tables=1,
            classified_tables=1,
            refined_tables_count=0,
            raw_images=2,
            classified_images=2,
            content_images=2,
            decorative_images=0,
        ),
        text=[],
        tables=[summary_table],
        images=[img_a, img_b],
    )
    with patch("app.services.image_retriever._load_enriched_classified_images", return_value=mock_cls):
        res = retrieve_images_for_query("doc_app_test", "give the diagram of Optical Gas Imaging Camera", Settings(), top_k=5)

    assert len(res.images) == 1
    assert res.images[0].image_id == "image_0014"
    assert res.images[0].exhibit_label == "Exhibit A"


def test_diagram_crop_excludes_header_logo_footer_and_below_paragraph(tmp_path: Path):
    import io
    from PIL import Image, ImageDraw
    import pymupdf
    from app.core.config import Settings
    from app.extraction.pdf_extractor import extract_pdf_document
    from app.classification.classifier import classify_document
    from app.services.image_retriever import retrieve_images_for_query

    settings = Settings(
        data_pdf_dir=str(tmp_path / "pdfs"),
        extracted_data_dir=str(tmp_path / "extracted"),
        chunk_outputs_dir=str(tmp_path / "chunks"),
        vector_store_dir=str(tmp_path / "vector_store"),
    )
    settings.pdf_storage_path.mkdir(parents=True, exist_ok=True)
    pdf_path = settings.pdf_storage_path / "layout_bleed_test.pdf"

    # Build a synthetic multi-page PDF with repeating header logo, footer bar, Exhibit A/B, and prose below
    doc = pymupdf.open()
    for p_idx in range(2):
        page = doc.new_page(width=612, height=792)
        # Running header logo (in top 14% band) + header title
        logo_img = Image.new("RGB", (120, 50), (34, 97, 146))
        draw = ImageDraw.Draw(logo_img)
        draw.ellipse((10, 8, 42, 40), fill=(255, 255, 255))
        logo_buf = io.BytesIO()
        logo_img.save(logo_buf, format="PNG")
        page.insert_image(pymupdf.Rect(48, 22, 168, 72), stream=logo_buf.getvalue())
        page.insert_text((190, 48), "CCAC OGMP Technical Guidance Document", fontsize=10)

        # Running footer line & text (in bottom 14% band)
        page.draw_rect(pymupdf.Rect(48, 735, 560, 737), color=(0.2, 0.2, 0.2), width=1.0)
        page.insert_text((480, 755), f"Page {p_idx + 1} of 2", fontsize=9)

        if p_idx == 1:
            # Exhibit A (top band)
            page.insert_text((95, 102), "Exhibit A - Wet Seal Venting to Atmosphere", fontsize=11)
            page.draw_rect(pymupdf.Rect(140, 120, 480, 290), color=(0, 0, 0), width=1.5)
            page.draw_rect(pymupdf.Rect(180, 160, 290, 230), color=(0.1, 0.3, 0.6), width=1.2)
            page.insert_text((200, 198), "Separator Drum", fontsize=9)

            # Exhibit B directly below Exhibit A with caption close to top border
            page.insert_text((95, 332), "Exhibit B - Wet Seal Captures and Recycles Degassing Vent", fontsize=11)
            page.draw_rect(pymupdf.Rect(110, 336, 515, 555), color=(0, 0, 0), width=1.5)
            page.draw_circle(pymupdf.Point(250, 445), 38, color=(0.8, 0.3, 0.2), width=1.4)
            page.insert_text((225, 448), "Shaft Seal", fontsize=9)

            # Below paragraph that must NOT be pulled into Exhibit B image crop or nearby_text
            page.insert_textbox(
                pymupdf.Rect(72, 570, 540, 670),
                "Detailed operating procedures require technicians to inspect pressure gauges weekly and record gas capture volumes across all centrifugal compressor manifolds to maintain full regulatory compliance.",
                fontsize=10.5,
            )
    doc.save(str(pdf_path))
    doc.close()

    doc_id = "layout_bleed_doc"
    extract_pdf_document(pdf_path=pdf_path, document_id=doc_id, settings=settings, original_filename="layout_bleed_test.pdf")
    cls = classify_document(document_id=doc_id, settings=settings, pdf_path=pdf_path)

    content_imgs = [im for im in cls.images if not im.is_decorative]
    assert len(content_imgs) == 2

    by_label = {im.exhibit_label: im for im in content_imgs}
    assert set(by_label.keys()) == {"Exhibit A", "Exhibit B"}

    ex_a = by_label["Exhibit A"]
    ex_b = by_label["Exhibit B"]
    # Strictly clear of running header logo (y<=72) and below paragraph (y>=570) and footer (y>=735)
    assert ex_a.bbox is not None and ex_a.bbox[1] > 85.0
    assert ex_b.bbox is not None and ex_b.bbox[1] > 320.0 and ex_b.bbox[3] < 570.0
    assert "regulatory compliance" not in (ex_b.nearby_text or "").lower()

    # Query specifically for Exhibit B returns ONLY Exhibit B (not Exhibit A or header logo)
    res = retrieve_images_for_query(
        doc_id,
        "give me the diagram of Wet Seal Captures and Recycles Degassing Vent",
        settings=settings,
    )
    assert len(res.images) == 1
    assert res.images[0].exhibit_label == "Exhibit B"

