import json
import logging
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from app.schemas.classification import ClassifiedDocumentResponse
from app.schemas.document import DocumentSummary
from app.schemas.evaluation import (
    DocumentChunkingEvaluationResponse,
    DocumentRelevanceEvaluationResponse,
)
from app.schemas.selection import ChunkingSelectionRecord

logger = logging.getLogger(__name__)

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS documents (
    document_id TEXT PRIMARY KEY,
    document_name TEXT NOT NULL,
    total_pages INTEGER NOT NULL,
    file_size_bytes INTEGER NOT NULL,
    file_sha256 TEXT,
    created_at TEXT NOT NULL,
    summary_json TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_documents_sha256 ON documents(file_sha256);

CREATE TABLE IF NOT EXISTS classification_stats (
    document_id TEXT PRIMARY KEY REFERENCES documents(document_id) ON DELETE CASCADE,
    clean_text_items INTEGER NOT NULL,
    boilerplate_text_items INTEGER NOT NULL,
    removed_table_duplicates INTEGER NOT NULL,
    classified_tables INTEGER NOT NULL,
    content_images INTEGER NOT NULL,
    decorative_images INTEGER NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chunking_evaluations (
    document_id TEXT PRIMARY KEY REFERENCES documents(document_id) ON DELETE CASCADE,
    recommended_method TEXT,
    recommended_method_label TEXT,
    recommended_score REAL,
    runner_up_method TEXT,
    score_margin REAL,
    close_tie_detected INTEGER NOT NULL DEFAULT 0,
    evaluated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chunking_selections (
    document_id TEXT PRIMARY KEY REFERENCES documents(document_id) ON DELETE CASCADE,
    selected_method TEXT NOT NULL,
    selected_method_label TEXT NOT NULL,
    selection_type TEXT NOT NULL,
    quality_score REAL,
    active_index_vector_count INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_scope TEXT NOT NULL,
    query TEXT NOT NULL,
    answer TEXT NOT NULL,
    active_method TEXT,
    retrieved_chunks INTEGER NOT NULL DEFAULT 0,
    model_name TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_chat_messages_scope ON chat_messages(document_scope, id);

CREATE TABLE IF NOT EXISTS relevance_evaluations (
    document_id TEXT PRIMARY KEY REFERENCES documents(document_id) ON DELETE CASCADE,
    best_method_by_relevance TEXT,
    best_relevance_score_pct REAL,
    overall_average_relevance_pct REAL,
    top_k INTEGER NOT NULL,
    questions_count INTEGER NOT NULL,
    status TEXT NOT NULL,
    evaluated_at TEXT NOT NULL,
    evaluation_fingerprint TEXT,
    best_method_by_selection TEXT,
    best_selection_score REAL,
    payload_json TEXT
);
"""


@contextmanager
def get_connection(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Open a configured SQLite connection with WAL mode and foreign keys enabled."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path) -> None:
    """Create SQLite schema tables and indexes if they do not exist."""
    with get_connection(db_path) as conn:
        conn.executescript(_SCHEMA_SQL)
    logger.info("SQLite database initialized cleanly.")


def _ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(_SCHEMA_SQL)
    existing_cols = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(relevance_evaluations)").fetchall()
    }
    if "evaluation_fingerprint" not in existing_cols:
        conn.execute(
            "ALTER TABLE relevance_evaluations ADD COLUMN evaluation_fingerprint TEXT"
        )
    if "best_method_by_selection" not in existing_cols:
        conn.execute(
            "ALTER TABLE relevance_evaluations ADD COLUMN best_method_by_selection TEXT"
        )
    if "best_selection_score" not in existing_cols:
        conn.execute(
            "ALTER TABLE relevance_evaluations ADD COLUMN best_selection_score REAL"
        )
    if "payload_json" not in existing_cols:
        conn.execute(
            "ALTER TABLE relevance_evaluations ADD COLUMN payload_json TEXT"
        )


def upsert_document(db_path: Path, summary: DocumentSummary) -> None:
    """Insert or update a document metadata record in SQLite."""
    created_iso = summary.created_at.isoformat()
    payload_json = summary.model_dump_json()
    with get_connection(db_path) as conn:
        _ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO documents (
                document_id, document_name, total_pages, file_size_bytes, file_sha256, created_at, summary_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(document_id) DO UPDATE SET
                document_name = excluded.document_name,
                total_pages = excluded.total_pages,
                file_size_bytes = excluded.file_size_bytes,
                file_sha256 = COALESCE(excluded.file_sha256, documents.file_sha256),
                summary_json = excluded.summary_json
            """,
            (
                summary.document_id,
                summary.document,
                summary.total_pages,
                summary.file_size_bytes,
                summary.file_sha256,
                created_iso,
                payload_json,
            ),
        )


def list_documents_from_db(db_path: Path) -> List[DocumentSummary]:
    """Return all documents stored in SQLite sorted newest first."""
    if not db_path.is_file():
        return []
    with get_connection(db_path) as conn:
        _ensure_schema(conn)
        rows = conn.execute(
            "SELECT summary_json FROM documents ORDER BY created_at DESC"
        ).fetchall()
    summaries: List[DocumentSummary] = []
    for row in rows:
        try:
            summaries.append(DocumentSummary.model_validate_json(row["summary_json"]))
        except Exception:
            continue
    return summaries


def get_document_from_db(db_path: Path, document_id: str) -> Optional[DocumentSummary]:
    """Return a single DocumentSummary by document_id from SQLite if present."""
    if not db_path.is_file():
        return None
    with get_connection(db_path) as conn:
        _ensure_schema(conn)
        row = conn.execute(
            "SELECT summary_json FROM documents WHERE document_id = ?",
            (document_id,),
        ).fetchone()
    if not row:
        return None
    return DocumentSummary.model_validate_json(row["summary_json"])


def find_document_by_sha256(db_path: Path, file_sha256: str) -> Optional[DocumentSummary]:
    """Look up an existing document by SHA-256 hash inside SQLite."""
    if not file_sha256 or not db_path.is_file():
        return None
    with get_connection(db_path) as conn:
        _ensure_schema(conn)
        row = conn.execute(
            "SELECT summary_json FROM documents WHERE file_sha256 = ? LIMIT 1",
            (file_sha256,),
        ).fetchone()
    if not row:
        return None
    return DocumentSummary.model_validate_json(row["summary_json"])


def upsert_classification_stats(db_path: Path, classified: ClassifiedDocumentResponse) -> None:
    """Persist Phase 3 classification counts for a document if the parent document row exists."""
    with get_connection(db_path) as conn:
        _ensure_schema(conn)
        parent = conn.execute(
            "SELECT 1 FROM documents WHERE document_id = ?",
            (classified.document_id,),
        ).fetchone()
        if not parent:
            return
        st = classified.stats
        conn.execute(
            """
            INSERT INTO classification_stats (
                document_id, clean_text_items, boilerplate_text_items, removed_table_duplicates,
                classified_tables, content_images, decorative_images, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(document_id) DO UPDATE SET
                clean_text_items = excluded.clean_text_items,
                boilerplate_text_items = excluded.boilerplate_text_items,
                removed_table_duplicates = excluded.removed_table_duplicates,
                classified_tables = excluded.classified_tables,
                content_images = excluded.content_images,
                decorative_images = excluded.decorative_images,
                updated_at = excluded.updated_at
            """,
            (
                classified.document_id,
                st.clean_text_items,
                st.boilerplate_text_items,
                st.removed_table_duplicates,
                st.classified_tables,
                st.content_images,
                st.decorative_images,
                classified.created_at.isoformat(),
            ),
        )


def upsert_chunking_evaluation(
    db_path: Path,
    evaluation: DocumentChunkingEvaluationResponse,
) -> None:
    """Persist winning evaluation scores and margins for a document."""
    rec = evaluation.recommendation
    with get_connection(db_path) as conn:
        _ensure_schema(conn)
        parent = conn.execute(
            "SELECT 1 FROM documents WHERE document_id = ?",
            (evaluation.document_id,),
        ).fetchone()
        if not parent:
            return
        conn.execute(
            """
            INSERT INTO chunking_evaluations (
                document_id, recommended_method, recommended_method_label, recommended_score,
                runner_up_method, score_margin, close_tie_detected, evaluated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(document_id) DO UPDATE SET
                recommended_method = excluded.recommended_method,
                recommended_method_label = excluded.recommended_method_label,
                recommended_score = excluded.recommended_score,
                runner_up_method = excluded.runner_up_method,
                score_margin = excluded.score_margin,
                close_tie_detected = excluded.close_tie_detected,
                evaluated_at = excluded.evaluated_at
            """,
            (
                evaluation.document_id,
                rec.recommended_method,
                rec.recommended_method_label,
                rec.recommended_score,
                rec.runner_up_method,
                rec.score_margin,
                1 if rec.close_tie_detected else 0,
                evaluation.evaluated_at.isoformat(),
            ),
        )


def upsert_chunking_selection(db_path: Path, record: ChunkingSelectionRecord) -> None:
    """Persist the active selected chunking method for a document."""
    with get_connection(db_path) as conn:
        _ensure_schema(conn)
        parent = conn.execute(
            "SELECT 1 FROM documents WHERE document_id = ?",
            (record.document_id,),
        ).fetchone()
        if not parent:
            return
        conn.execute(
            """
            INSERT INTO chunking_selections (
                document_id, selected_method, selected_method_label, selection_type,
                quality_score, active_index_vector_count, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(document_id) DO UPDATE SET
                selected_method = excluded.selected_method,
                selected_method_label = excluded.selected_method_label,
                selection_type = excluded.selection_type,
                quality_score = excluded.quality_score,
                active_index_vector_count = excluded.active_index_vector_count,
                updated_at = excluded.updated_at
            """,
            (
                record.document_id,
                record.selected_method,
                record.selected_method_label,
                record.selection_type,
                record.quality_score,
                record.active_index_vector_count,
                record.selected_at.isoformat(),
            ),
        )


def upsert_relevance_evaluation(
    db_path: Path,
    evaluation: DocumentRelevanceEvaluationResponse,
) -> None:
    """Persist the complete context relevance evaluation record and summary in SQLite."""
    with get_connection(db_path) as conn:
        _ensure_schema(conn)
        parent = conn.execute(
            "SELECT 1 FROM documents WHERE document_id = ?",
            (evaluation.document_id,),
        ).fetchone()
        if not parent:
            return
        evaluated_iso = (
            evaluation.evaluated_at.isoformat()
            if evaluation.evaluated_at is not None
            else datetime.now(timezone.utc).isoformat()
        )
        payload_json = evaluation.model_dump_json()
        conn.execute(
            """
            INSERT INTO relevance_evaluations (
                document_id, best_method_by_relevance, best_relevance_score_pct,
                overall_average_relevance_pct, top_k, questions_count, status, evaluated_at,
                evaluation_fingerprint, best_method_by_selection, best_selection_score, payload_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(document_id) DO UPDATE SET
                best_method_by_relevance = excluded.best_method_by_relevance,
                best_relevance_score_pct = excluded.best_relevance_score_pct,
                overall_average_relevance_pct = excluded.overall_average_relevance_pct,
                top_k = excluded.top_k,
                questions_count = excluded.questions_count,
                status = excluded.status,
                evaluated_at = excluded.evaluated_at,
                evaluation_fingerprint = excluded.evaluation_fingerprint,
                best_method_by_selection = excluded.best_method_by_selection,
                best_selection_score = excluded.best_selection_score,
                payload_json = excluded.payload_json
            """,
            (
                evaluation.document_id,
                evaluation.best_method_by_relevance,
                evaluation.best_relevance_score_pct,
                evaluation.overall_average_relevance_pct,
                int(evaluation.top_k),
                len(evaluation.questions),
                evaluation.status,
                evaluated_iso,
                evaluation.evaluation_fingerprint,
                evaluation.best_method_by_selection,
                evaluation.best_selection_score,
                payload_json,
            ),
        )


def get_relevance_evaluation_from_db(
    db_path: Path,
    document_id: str,
) -> Optional[DocumentRelevanceEvaluationResponse]:
    """Load full persisted DocumentRelevanceEvaluationResponse from SQLite if present."""
    if not db_path.is_file():
        return None
    with get_connection(db_path) as conn:
        _ensure_schema(conn)
        row = conn.execute(
            "SELECT payload_json FROM relevance_evaluations WHERE document_id = ?",
            (document_id,),
        ).fetchone()
    if not row or not row["payload_json"]:
        return None
    try:
        return DocumentRelevanceEvaluationResponse.model_validate_json(row["payload_json"])
    except Exception as exc:
        logger.warning("Failed to parse saved relevance payload in SQLite for '%s': %s", document_id, exc)
        return None


def record_chat_message(
    db_path: Path,
    document_scope: str,
    query: str,
    answer: str,
    active_method: Optional[str],
    retrieved_chunks: int,
    model_name: str,
) -> None:
    """Append a RAG chat exchange to SQLite chat_messages."""
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_connection(db_path) as conn:
        _ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO chat_messages (
                document_scope, query, answer, active_method, retrieved_chunks, model_name, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                document_scope,
                query,
                answer,
                active_method,
                int(retrieved_chunks),
                model_name,
                now_iso,
            ),
        )


def list_recent_chat_messages(
    db_path: Path,
    document_scope: Optional[str] = None,
    limit: int = 50,
) -> List[Dict[str, Any]]:
    """Fetch recent persisted chat messages ordered newest first."""
    if not db_path.is_file():
        return []
    safe_limit = max(1, min(limit, 200))
    with get_connection(db_path) as conn:
        _ensure_schema(conn)
        if document_scope:
            rows = conn.execute(
                """
                SELECT id, document_scope, query, answer, active_method, retrieved_chunks, model_name, created_at
                FROM chat_messages
                WHERE document_scope = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (document_scope, safe_limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, document_scope, query, answer, active_method, retrieved_chunks, model_name, created_at
                FROM chat_messages
                ORDER BY id DESC
                LIMIT ?
                """,
                (safe_limit,),
            ).fetchall()
    return [dict(r) for r in rows]


def get_database_status(db_path: Path) -> Dict[str, Any]:
    """Verify SQLite connectivity and return table row counts without exposing filesystem paths."""
    with get_connection(db_path) as conn:
        _ensure_schema(conn)
        tables = (
            "documents",
            "classification_stats",
            "chunking_evaluations",
            "chunking_selections",
            "relevance_evaluations",
            "chat_messages",
        )
        counts: Dict[str, int] = {}
        for tbl in tables:
            row = conn.execute(f"SELECT COUNT(*) AS cnt FROM {tbl}").fetchone()
            counts[tbl] = int(row["cnt"]) if row else 0
    return {
        "engine": "sqlite",
        "connected": True,
        "tables": counts,
    }


def sync_existing_data_to_db(
    extracted_root: Path,
    chunk_outputs_root: Path,
    db_path: Path,
) -> int:
    """Backfill existing filesystem metadata/classification/evaluation/selection into SQLite."""
    init_db(db_path)
    meta_dir = extracted_root / "metadata"
    if not meta_dir.is_dir():
        return 0

    synced = 0
    for meta_file in meta_dir.glob("*.json"):
        try:
            raw = json.loads(meta_file.read_text(encoding="utf-8"))
            summary = DocumentSummary.model_validate(raw["summary"])
            upsert_document(db_path, summary)
            synced += 1

            cls_file = extracted_root / "classified" / f"{summary.document_id}.json"
            if cls_file.is_file():
                classified = ClassifiedDocumentResponse.model_validate_json(
                    cls_file.read_text(encoding="utf-8")
                )
                upsert_classification_stats(db_path, classified)

            eval_file = chunk_outputs_root / summary.document_id / "evaluation.json"
            if eval_file.is_file():
                ev = DocumentChunkingEvaluationResponse.model_validate_json(
                    eval_file.read_text(encoding="utf-8")
                )
                upsert_chunking_evaluation(db_path, ev)

            sel_file = chunk_outputs_root / summary.document_id / "selection.json"
            if sel_file.is_file():
                sel = ChunkingSelectionRecord.model_validate_json(
                    sel_file.read_text(encoding="utf-8")
                )
                upsert_chunking_selection(db_path, sel)

            rel_file = chunk_outputs_root / summary.document_id / "relevance_evaluation.json"
            if rel_file.is_file():
                rel = DocumentRelevanceEvaluationResponse.model_validate_json(
                    rel_file.read_text(encoding="utf-8")
                )
                upsert_relevance_evaluation(db_path, rel)
        except Exception as exc:
            logger.warning("Skipped SQLite sync for '%s': %s", meta_file.name, exc)
    return synced
