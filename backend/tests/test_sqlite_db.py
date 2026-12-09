from pathlib import Path
from unittest.mock import patch

import pymupdf
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.db.database import get_connection, get_database_status, sync_existing_data_to_db
from app.main import app


def _make_pdf_bytes(text: str = "Oil and gas pneumatic controller mitigation guide for SQLite testing.") -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 72), text * 3, fontsize=11)
    raw = doc.tobytes()
    doc.close()
    return raw


def test_sqlite_database_persistence_and_status(tmp_path: Path):
    test_settings = Settings(
        data_pdf_dir=str(tmp_path / "pdfs"),
        extracted_data_dir=str(tmp_path / "extracted"),
        chunk_outputs_dir=str(tmp_path / "chunks"),
        vector_store_dir=str(tmp_path / "vector_store"),
    )
    app.dependency_overrides[get_settings] = lambda: test_settings
    client = TestClient(app)

    try:
        health = client.get("/api/health")
        assert health.status_code == 200
        h_body = health.json()
        assert h_body["status"] == "ok"
        assert h_body["database"] == "sqlite"
        assert h_body["database_connected"] is True

        up = client.post(
            "/api/documents/upload",
            files={"file": ("sqlite_guide.pdf", _make_pdf_bytes(), "application/pdf")},
        )
        assert up.status_code == 201
        doc_id = up.json()["document_id"]

        db_file = test_settings.sqlite_db_file
        assert db_file.is_file()

        status_res = client.get("/api/database/status")
        assert status_res.status_code == 200
        st = status_res.json()
        assert st["engine"] == "sqlite"
        assert st["connected"] is True
        assert st["tables"]["documents"] >= 1
        assert st["tables"]["classification_stats"] >= 1
        assert st["tables"]["chunking_evaluations"] >= 1
        assert st["tables"]["chunking_selections"] >= 1

        # Verify actual rows inside SQLite
        with get_connection(db_file) as conn:
            doc_row = conn.execute(
                "SELECT document_name, total_pages FROM documents WHERE document_id = ?",
                (doc_id,),
            ).fetchone()
            assert doc_row is not None
            assert doc_row["document_name"] == "sqlite_guide.pdf"

        # Chat exchange is logged to chat_messages
        with patch(
            "app.services.rag_service.generate_grounded_answer",
            return_value="Pneumatic controllers regulate process pressure (Page 1).",
        ):
            chat_res = client.post(
                f"/api/documents/{doc_id}/chat",
                json={"query": "What is this document about?", "top_k": 3},
            )
        assert chat_res.status_code == 200, chat_res.text

        hist_res = client.get(f"/api/documents/{doc_id}/chat/history")
        assert hist_res.status_code == 200
        hist = hist_res.json()
        assert hist["count"] >= 1
        assert hist["messages"][0]["query"] == "What is this document about?"

        # Backfill/sync remains idempotent
        synced = sync_existing_data_to_db(
            test_settings.extracted_storage_path,
            test_settings.chunk_outputs_path,
            test_settings.sqlite_db_file,
        )
        assert synced >= 1
        assert get_database_status(db_file)["tables"]["documents"] == 1
    finally:
        app.dependency_overrides.clear()
