from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.config import Settings, get_settings
from app.db.database import list_recent_chat_messages
from app.schemas.rag import RagChatRequest, RagChatResponse
from app.services.gemini_service import (
    GeminiConfigurationError,
    GeminiServiceError,
)
from app.services.rag_service import answer_document_question

router = APIRouter(prefix="/api/documents", tags=["rag"])


@router.post("/chat", response_model=RagChatResponse)
def chat_across_documents(
    payload: RagChatRequest,
    settings: Settings = Depends(get_settings),
) -> RagChatResponse:
    """Answer a question across all uploaded documents using each document's active chunking method."""
    try:
        cross_req = payload.model_copy(update={"search_all_documents": True})
        return answer_document_question(
            document_id="",
            request=cross_req,
            settings=settings,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except GeminiConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except GeminiServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.get("/{document_id}/chat/history")
def get_document_chat_history(
    document_id: str,
    limit: int = Query(default=25, ge=1, le=200),
    settings: Settings = Depends(get_settings),
) -> dict:
    """Return persisted SQLite RAG chat messages for a document."""
    messages = list_recent_chat_messages(
        settings.sqlite_db_file,
        document_scope=document_id,
        limit=limit,
    )
    return {
        "document_id": document_id,
        "count": len(messages),
        "messages": messages,
    }


@router.post("/{document_id}/chat", response_model=RagChatResponse)
def chat_with_document(
    document_id: str,
    payload: RagChatRequest,
    settings: Settings = Depends(get_settings),
) -> RagChatResponse:
    """Answer a question about a document using Phase 7 retrieval + Gemini generation."""
    try:
        return answer_document_question(
            document_id=document_id,
            request=payload,
            settings=settings,
        )
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except GeminiConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except GeminiServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.get("/{document_id}/chat/history")
def get_document_chat_history(
    document_id: str,
    limit: int = Query(default=25, ge=1, le=200),
    settings: Settings = Depends(get_settings),
) -> dict:
    """Return persisted SQLite RAG chat messages for a document."""
    messages = list_recent_chat_messages(
        settings.sqlite_db_file,
        document_scope=document_id,
        limit=limit,
    )
    return {
        "document_id": document_id,
        "count": len(messages),
        "messages": messages,
    }
