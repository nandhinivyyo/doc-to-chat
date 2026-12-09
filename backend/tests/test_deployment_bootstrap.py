from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.db.database import get_database_status, sync_existing_data_to_db
from app.main import app
from app.services.bootstrap_restore import (
    create_dataset_bundle,
    restore_seed_bundle_if_empty,
)


def _sample_pdf_bytes() -> bytes:
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((50, 72), "Deployment bootstrap test document for SQLite and FAISS restoration.", fontsize=11)
    raw = doc.tobytes()
    doc.close()
    return raw


def test_dataset_package_and_cold_start_restore(tmp_path: Path):
    src_settings = Settings(
        data_pdf_dir=str(tmp_path / "src_pdfs"),
        extracted_data_dir=str(tmp_path / "src_extracted"),
        chunk_outputs_dir=str(tmp_path / "src_chunks"),
        vector_store_dir=str(tmp_path / "src_vectors"),
    )
    app.dependency_overrides[get_settings] = lambda: src_settings
    client = TestClient(app)

    try:
        up = client.post(
            "/api/documents/upload",
            files={"file": ("bootstrap_doc.pdf", _sample_pdf_bytes(), "application/pdf")},
        )
        assert up.status_code == 201
        doc_id = up.json()["document_id"]
    finally:
        app.dependency_overrides.clear()

    bundle_path = tmp_path / "seed_bundle.tar.gz"
    pkg_stats = create_dataset_bundle(src_settings, bundle_path)
    assert pkg_stats["files_packaged"] > 0
    assert bundle_path.is_file()

    # Restore into empty cold-start directories
    dst_settings = Settings(
        data_pdf_dir=str(tmp_path / "dst_pdfs"),
        extracted_data_dir=str(tmp_path / "dst_extracted"),
        chunk_outputs_dir=str(tmp_path / "dst_chunks"),
        vector_store_dir=str(tmp_path / "dst_vectors"),
        bootstrap_bundle_path=str(bundle_path),
    )

    res1 = restore_seed_bundle_if_empty(dst_settings)
    assert res1["status"] == "restored_from_file"
    assert int(res1["restored_files"]) == pkg_stats["files_packaged"]

    # Subsequent startup must NOT overwrite non-empty data
    res2 = restore_seed_bundle_if_empty(dst_settings)
    assert res2["status"] == "skipped_non_empty"

    # Verify restored SQLite & FAISS indexes cleanly
    synced = sync_existing_data_to_db(
        dst_settings.extracted_storage_path,
        dst_settings.chunk_outputs_path,
        dst_settings.sqlite_db_file,
    )
    assert synced == 1
    db_status = get_database_status(dst_settings.sqlite_db_file)
    assert db_status["tables"]["documents"] == 1
    assert db_status["tables"]["chunking_selections"] == 1
    assert (dst_settings.vector_store_path / doc_id / "active_text" / "index.faiss").is_file()
