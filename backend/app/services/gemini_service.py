import logging
import random
import time
from typing import List, Optional, Sequence

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

logger = logging.getLogger(__name__)

GROUNDING_SYSTEM_INSTRUCTION = (
    "You are a helpful document question-answering assistant.\n"
    "Answer the user's question using ONLY the provided document context.\n"
    "Do not use outside knowledge, and do not invent or guess facts.\n"
    "If the answer cannot be found in the provided document context, clearly state: "
    '"The requested information is not available in the provided document context."\n\n'
    "STYLE AND CLARITY RULES:\n"
    "- Use simple, beginner-friendly, everyday English that anyone can understand.\n"
    "- Answer the user's question directly first, then explain the main point in simple words.\n"
    "- Avoid unnecessarily complicated technical words or jargon. If a technical term from the document is necessary, briefly explain what it means in plain words.\n"
    "- Keep answers concise by default; avoid lengthy or repetitive explanations and unnecessary background information.\n"
    "- Prefer short paragraphs and clear bullet points when helpful.\n"
    "- Include a short example ONLY when it helps explain a difficult idea and is directly supported by the document context.\n"
    "- Provide more detail only when the user explicitly asks for a detailed explanation.\n"
    "- Cite the supporting page or source naturally when available."
)


class GeminiConfigurationError(Exception):
    """Raised when GEMINI_API_KEY or model configuration is missing or invalid."""


class GeminiServiceError(Exception):
    """Raised when calling the Gemini API fails or returns a malformed/empty response."""


def _sanitize_error_message(message: str, api_key: str) -> str:
    """Ensure raw API keys or credentials are never leaked in error strings or logs."""
    cleaned = message
    if api_key and api_key in cleaned:
        cleaned = cleaned.replace(api_key, "[REDACTED]")
    return cleaned


def build_gemini_prompt(question: str, document_context: str) -> str:
    """Combine retrieved document context with the user's question."""
    return (
        f"{document_context}\n\n"
        f"USER QUESTION:\n{question.strip()}\n\n"
        "Answer using ONLY the provided DOCUMENT CONTEXT above."
    )


def _extract_response_text(response: object) -> Optional[str]:
    """Safely extract generated text from a Gemini response object."""
    text = getattr(response, "text", None)
    if isinstance(text, str) and text.strip():
        return text.strip()

    candidates = getattr(response, "candidates", None) or []
    parts_text = []
    for candidate in candidates:
        content = getattr(candidate, "content", None)
        parts = getattr(content, "parts", None) or []
        for part in parts:
            part_text = getattr(part, "text", None)
            if isinstance(part_text, str) and part_text.strip():
                parts_text.append(part_text.strip())
    if parts_text:
        return "\n".join(parts_text)
    return None


class _RetryableModelError(GeminiServiceError):
    """Internal marker for model-level quota/5xx/504/404/timeout errors eligible for retry or fallback."""

    def __init__(self, message: str, should_backoff_same_model: bool = True) -> None:
        super().__init__(message)
        self.should_backoff_same_model = should_backoff_same_model


def _call_single_gemini_model(
    client: genai.Client,
    model_name: str,
    user_prompt: str,
    api_key: str,
    timeout_seconds: float,
    system_instruction: str = GROUNDING_SYSTEM_INSTRUCTION,
    temperature: float = 0.1,
    response_mime_type: Optional[str] = None,
) -> str:
    """Call one Gemini model and return extracted answer text."""
    config_kwargs = {
        "system_instruction": system_instruction,
        "temperature": temperature,
    }
    if response_mime_type:
        config_kwargs["response_mime_type"] = response_mime_type

    try:
        response = client.models.generate_content(
            model=model_name,
            contents=user_prompt,
            config=types.GenerateContentConfig(**config_kwargs),
        )
    except genai_errors.APIError as exc:
        status_code = getattr(exc, "code", None)
        safe_msg = _sanitize_error_message(str(exc), api_key)
        logger.warning("Gemini APIError (model=%s, code=%s): %s", model_name, status_code, safe_msg)

        lowered = safe_msg.lower()
        if status_code in (401, 403) or "api key" in lowered or "api_key" in lowered:
            raise GeminiServiceError(
                "Gemini API rejected the configured credentials. Verify your local GEMINI_API_KEY."
            ) from exc
        if status_code == 429 or "rate limit" in lowered or "quota" in lowered or "resource_exhausted" in lowered:
            raise _RetryableModelError(
                "Gemini API rate limit or quota exceeded (429). Please retry shortly.",
                should_backoff_same_model=True,
            ) from exc
        if status_code == 504 or "deadline_exceeded" in lowered or "504" in lowered:
            raise _RetryableModelError(
                f"Gemini API gateway timeout (504) on '{model_name}'. Retrying request.",
                should_backoff_same_model=True,
            ) from exc
        if status_code in (500, 502, 503) or "unavailable" in lowered or "high demand" in lowered:
            raise _RetryableModelError(
                f"Gemini model '{model_name}' is temporarily unavailable ({status_code or '5xx'}). Please retry.",
                should_backoff_same_model=True,
            ) from exc
        if status_code == 404 or "not_found" in lowered:
            raise _RetryableModelError(
                f"Gemini model '{model_name}' is unavailable on this account.",
                should_backoff_same_model=False,
            ) from exc
        raise GeminiServiceError(
            f"Gemini API request failed (status {status_code or 'unknown'})."
        ) from exc
    except TimeoutError as exc:
        logger.warning("Gemini request timed out after %.1fs.", timeout_seconds)
        raise _RetryableModelError(
            "Gemini API request timed out. Please try again.",
            should_backoff_same_model=True,
        ) from exc
    except OSError as exc:
        safe_msg = _sanitize_error_message(str(exc), api_key)
        logger.warning("Gemini network/connection error: %s", safe_msg)
        raise _RetryableModelError(
            "Network error while contacting Gemini API. Check internet connectivity.",
            should_backoff_same_model=True,
        ) from exc
    except Exception as exc:
        safe_msg = _sanitize_error_message(str(exc), api_key)
        logger.warning("Unexpected error calling Gemini API: %s", safe_msg)
        lowered = safe_msg.lower()
        if "timeout" in lowered or "timed out" in lowered or "deadline" in lowered or "504" in lowered:
            raise _RetryableModelError(
                "Gemini API request timed out. Please try again.",
                should_backoff_same_model=True,
            ) from exc
        if "connect" in lowered or "network" in lowered or "dns" in lowered:
            raise _RetryableModelError(
                "Network error while contacting Gemini API. Check internet connectivity.",
                should_backoff_same_model=True,
            ) from exc
        raise GeminiServiceError("Failed to generate an answer from Gemini API.") from exc

    answer_text = _extract_response_text(response)
    if not answer_text:
        raise GeminiServiceError("Gemini API returned an empty or malformed response.")

    return answer_text


def _invoke_gemini_with_retries(
    user_prompt: str,
    api_key: str,
    model_name: str,
    timeout_seconds: float,
    fallback_models: Optional[Sequence[str]],
    system_instruction: str,
    temperature: float,
    response_mime_type: Optional[str],
    max_retries_per_model: int = 2,
    retry_backoff_seconds: float = 0.75,
) -> str:
    """Invoke Gemini across candidate models with bounded exponential backoff on transient errors."""
    cleaned_key = api_key.strip() if isinstance(api_key, str) else ""
    if not cleaned_key:
        raise GeminiConfigurationError(
            "GEMINI_API_KEY is not configured. Add GEMINI_API_KEY to your local .env file."
        )

    cleaned_model = model_name.strip() if isinstance(model_name, str) else ""
    if not cleaned_model:
        raise GeminiConfigurationError("GEMINI_MODEL is not configured.")

    timeout_ms = max(1000, int(timeout_seconds * 1000))
    candidate_models: List[str] = [cleaned_model]
    if fallback_models:
        for fb in fallback_models:
            cleaned_fb = fb.strip() if isinstance(fb, str) else ""
            if cleaned_fb and cleaned_fb not in candidate_models:
                candidate_models.append(cleaned_fb)

    client = genai.Client(
        api_key=cleaned_key,
        http_options=types.HttpOptions(timeout=timeout_ms),
    )

    last_retryable_exc: Optional[GeminiServiceError] = None
    attempts_limit = max(1, 1 + max_retries_per_model)
    for model_idx, candidate in enumerate(candidate_models):
        for attempt in range(attempts_limit):
            try:
                answer_text = _call_single_gemini_model(
                    client=client,
                    model_name=candidate,
                    user_prompt=user_prompt,
                    api_key=cleaned_key,
                    timeout_seconds=timeout_seconds,
                    system_instruction=system_instruction,
                    temperature=temperature,
                    response_mime_type=response_mime_type,
                )
                if model_idx > 0 or attempt > 0:
                    logger.info(
                        "Gemini succeeded on model '%s' (attempt %d/%d).",
                        candidate,
                        attempt + 1,
                        attempts_limit,
                    )
                return answer_text
            except _RetryableModelError as exc:
                last_retryable_exc = exc
                if not exc.should_backoff_same_model or attempt >= attempts_limit - 1:
                    break
                if retry_backoff_seconds > 0:
                    delay = min(6.0, retry_backoff_seconds * (2 ** attempt)) + random.uniform(0.0, 0.25)
                    time.sleep(delay)

    assert last_retryable_exc is not None
    raise last_retryable_exc


def generate_grounded_answer(
    question: str,
    document_context: str,
    api_key: str,
    model_name: str,
    timeout_seconds: float = 30.0,
    fallback_models: Optional[Sequence[str]] = None,
) -> str:
    """Send grounded RAG instructions, retrieved context, and question to Google Gemini."""
    if not document_context or not document_context.strip():
        raise ValueError("document_context must not be empty when calling Gemini.")

    user_prompt = build_gemini_prompt(question=question, document_context=document_context)
    return _invoke_gemini_with_retries(
        user_prompt=user_prompt,
        api_key=api_key,
        model_name=model_name,
        timeout_seconds=timeout_seconds,
        fallback_models=fallback_models,
        system_instruction=GROUNDING_SYSTEM_INSTRUCTION,
        temperature=0.1,
        response_mime_type=None,
        max_retries_per_model=1,
    )


def generate_structured_json_response(
    system_instruction: str,
    user_prompt: str,
    api_key: str,
    model_name: str,
    timeout_seconds: float = 45.0,
    fallback_models: Optional[Sequence[str]] = None,
    max_retries_per_model: int = 2,
    retry_backoff_seconds: float = 0.75,
) -> str:
    """Invoke Gemini with JSON output mode, retries on 504/5xx/429, and model fallback."""
    return _invoke_gemini_with_retries(
        user_prompt=user_prompt,
        api_key=api_key,
        model_name=model_name,
        timeout_seconds=timeout_seconds,
        fallback_models=fallback_models,
        system_instruction=system_instruction,
        temperature=0.0,
        response_mime_type="application/json",
        max_retries_per_model=max_retries_per_model,
        retry_backoff_seconds=retry_backoff_seconds,
    )
