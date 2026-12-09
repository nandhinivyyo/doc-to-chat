import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.chunks import router as chunks_router
from app.api.documents import router as documents_router
from app.api.embeddings import router as embeddings_router
from app.api.rag import router as rag_router
from app.api.search import router as search_router
from app.core.config import Settings, get_settings
from app.core.logging_config import setup_logging
from app.db.database import get_database_status, sync_existing_data_to_db
from app.services.bootstrap_restore import restore_seed_bundle_if_empty

settings = get_settings()
setup_logging(settings.log_level)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.pdf_storage_path.mkdir(parents=True, exist_ok=True)
    settings.extracted_storage_path.mkdir(parents=True, exist_ok=True)
    try:
        bootstrap_info = restore_seed_bundle_if_empty(settings)
        if bootstrap_info.get("restored_files"):
            logger.info("Seed dataset bootstrap: %s", bootstrap_info)
    except Exception as exc:
        logger.warning("Seed dataset bootstrap skipped: %s", exc)
    try:
        synced = sync_existing_data_to_db(
            extracted_root=settings.extracted_storage_path,
            chunk_outputs_root=settings.chunk_outputs_path,
            db_path=settings.sqlite_db_file,
        )
        logger.info("SQLite database connected and synchronized (%d document(s)).", synced)
    except Exception as exc:
        logger.warning("SQLite startup sync skipped: %s", exc)
    logger.info("Starting %s (env=%s)", settings.app_name, settings.app_env)
    yield
    logger.info("Shutting down %s", settings.app_name)


app = FastAPI(
    title=settings.app_name,
    version="0.8.0",
    description="Phase 1-8: PDF ingestion, extraction, classification, 8-method chunking, visualization, FAISS embeddings, semantic search, and Gemini RAG chatbot API.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_origin_regex=settings.cors_origin_regex,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(documents_router)
app.include_router(chunks_router)
app.include_router(embeddings_router)
app.include_router(search_router)
app.include_router(rag_router)


@app.get("/api/health", tags=["health"])
def health_check(active_settings: Settings = Depends(get_settings)) -> dict:
    """Verify backend service and SQLite database availability."""
    try:
        db_info = get_database_status(active_settings.sqlite_db_file)
        db_ok = bool(db_info.get("connected"))
    except Exception:
        db_ok = False
    return {
        "status": "ok",
        "phase": "Phase 8 - RAG Chatbot with Gemini API",
        "database": "sqlite",
        "database_connected": db_ok,
    }


@app.get("/api/database/status", tags=["health"])
def database_status(active_settings: Settings = Depends(get_settings)) -> dict:
    """Return SQLite connection status and table row counts."""
    return get_database_status(active_settings.sqlite_db_file)

