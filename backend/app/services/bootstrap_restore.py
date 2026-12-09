import logging
import os
import sqlite3
import tarfile
import tempfile
import urllib.request
from contextlib import closing
from pathlib import Path
from typing import Dict, Optional

from app.core.config import Settings

logger = logging.getLogger(__name__)


def create_dataset_bundle(settings: Settings, output_tar_gz: Path) -> Dict[str, int]:
    """Package existing PDFs, extracted data, SQLite DB, chunks, and FAISS indexes into .tar.gz.

    Uses read-only inspection plus SQLite's online backup API so existing project data is never
    modified, overwritten, or locked.
    """
    output_tar_gz.parent.mkdir(parents=True, exist_ok=True)
    mappings = [
        (settings.pdf_storage_path, "data_pdfs"),
        (settings.extracted_storage_path, "extracted_data"),
        (settings.chunk_outputs_path, "chunk_outputs"),
        (settings.vector_store_path, "vector_store"),
    ]
    file_count = 0

    with tempfile.TemporaryDirectory(prefix="db_snap_") as tmp_dir:
        snap_db = Path(tmp_dir) / "snapshot.db"
        with tarfile.open(output_tar_gz, "w:gz") as tf:
            for src_dir, arc_prefix in mappings:
                if not src_dir.is_dir():
                    continue
                for item in sorted(src_dir.rglob("*")):
                    if not item.is_file():
                        continue
                    if item.name.endswith(("-wal", "-shm", ".db-wal", ".db-shm")):
                        continue
                    rel = item.relative_to(src_dir)
                    arcname = f"{arc_prefix}/{rel.as_posix()}"
                    if item.resolve() == settings.sqlite_db_file.resolve():
                        with (
                            closing(sqlite3.connect(str(item))) as src_conn,
                            closing(sqlite3.connect(str(snap_db))) as dst_conn,
                        ):
                            src_conn.backup(dst_conn)
                        tf.add(snap_db, arcname=arcname)
                        snap_db.unlink(missing_ok=True)
                    else:
                        tf.add(item, arcname=arcname)
                    file_count += 1

    return {
        "files_packaged": file_count,
        "bundle_bytes": int(output_tar_gz.stat().st_size),
    }


def _extract_bundle_to_targets(archive_path: Path, settings: Settings) -> int:
    """Safely extract packaged directories from a .tar.gz bundle into configured paths."""
    target_map = {
        "data_pdfs": settings.pdf_storage_path,
        "extracted_data": settings.extracted_storage_path,
        "chunk_outputs": settings.chunk_outputs_path,
        "vector_store": settings.vector_store_path,
    }
    for target_dir in target_map.values():
        target_dir.mkdir(parents=True, exist_ok=True)

    restored = 0
    with tarfile.open(archive_path, "r:gz") as tf:
        for member in tf.getmembers():
            if not member.isfile():
                continue
            parts = Path(member.name).parts
            if not parts or ".." in parts or parts[0] not in target_map:
                continue
            if os.path.isabs(member.name):
                continue
            dest_root = target_map[parts[0]].resolve()
            dest_path = dest_root.joinpath(*parts[1:]).resolve()
            if dest_root not in dest_path.parents and dest_path != dest_root:
                continue
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            with tf.extractfile(member) as src_f, open(dest_path, "wb") as out_f:
                if src_f is not None:
                    out_f.write(src_f.read())
                    restored += 1
    return restored


def restore_seed_bundle_if_empty(settings: Settings) -> Dict[str, object]:
    """Restore pre-packaged dataset on cold startup only if no metadata files exist yet.

    Never overwrites existing local data.
    """
    metadata_dir = settings.extracted_storage_path / "metadata"
    existing_docs = list(metadata_dir.glob("*.json")) if metadata_dir.is_dir() else []
    if existing_docs:
        return {"status": "skipped_non_empty", "existing_documents": len(existing_docs), "restored_files": 0}

    local_bundle: Optional[Path] = None
    if settings.bootstrap_bundle_path and settings.bootstrap_bundle_path.strip():
        candidate = Path(settings.bootstrap_bundle_path.strip())
        if candidate.is_file():
            local_bundle = candidate

    if local_bundle is not None:
        restored = _extract_bundle_to_targets(local_bundle, settings)
        logger.info("Restored %d pre-processed dataset files from local seed bundle.", restored)
        return {"status": "restored_from_file", "restored_files": restored}

    bundle_url = (settings.bootstrap_bundle_url or "").strip()
    if bundle_url.startswith(("http://", "https://")):
        with tempfile.TemporaryDirectory(prefix="seed_dl_") as tmp_dir:
            tmp_archive = Path(tmp_dir) / "seed_bundle.tar.gz"
            logger.info("Downloading pre-processed seed dataset bundle for cold-start restore...")
            urllib.request.urlretrieve(bundle_url, str(tmp_archive))
            restored = _extract_bundle_to_targets(tmp_archive, settings)
            logger.info("Restored %d pre-processed dataset files from remote seed URL.", restored)
            return {"status": "restored_from_url", "restored_files": restored}

    return {"status": "not_configured", "restored_files": 0}
