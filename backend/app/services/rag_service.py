import logging
from typing import Dict, List, Optional, Tuple

from app.core.config import Settings
from app.db.database import record_chat_message
from app.extraction.storage import list_document_summaries
from app.schemas.rag import (
    RagChatRequest,
    RagChatResponse,
    RagImageAttachment,
    RagSourceReference,
    RagTableAttachment,
)
from app.schemas.search import SemanticSearchRequest, SemanticSearchResult
from app.services.chunking_selection import load_selection_record
from app.services.context_builder import (
    build_document_context,
    extract_source_references,
)
from app.services.gemini_service import generate_grounded_answer
from app.services.image_retriever import (
    is_explanatory_diagram_query,
    retrieve_images_for_query,
)
from app.services.semantic_search import search_document
from app.services.table_retriever import (
    resolve_table_attachments_from_search,
    retrieve_tables_for_query,
)

logger = logging.getLogger(__name__)

NO_RELEVANT_CONTEXT_MESSAGE = "No relevant information was found in the document."
OUT_OF_DOCUMENT_REFUSAL_MESSAGE = (
    "The requested information is not available in the provided document context."
)
MISSING_IMAGE_REFUSAL_MESSAGE = "The requested image was not found in the uploaded document."


def _answer_across_multiple_documents(
    request: RagChatRequest,
    settings: Settings,
) -> RagChatResponse:
    """Retrieve and synthesize answers across multiple uploaded PDFs using each doc's active method."""
    all_summaries = list_document_summaries(settings.extracted_storage_path)
    if request.document_ids:
        wanted = set(request.document_ids)
        target_summaries = [s for s in all_summaries if s.document_id in wanted]
    else:
        target_summaries = all_summaries

    if not target_summaries:
        return RagChatResponse(
            query=request.query,
            answer=NO_RELEVANT_CONTEXT_MESSAGE,
            sources=[],
            tables=[],
            images=[],
            retrieved_chunks=0,
            model=settings.gemini_model,
        )

    doc_names: Dict[str, str] = {s.document_id: s.document for s in target_summaries}

    # Check tables across documents
    all_tables: List[Tuple[float, RagTableAttachment, RagSourceReference]] = []
    any_table_query = False
    for summary in target_summaries:
        try:
            tbl_res = retrieve_tables_for_query(
                document_id=summary.document_id,
                query=request.query,
                settings=settings,
                max_tables=2,
            )
            if tbl_res.is_table_query:
                any_table_query = True
                for tbl, src in zip(tbl_res.tables, tbl_res.sources):
                    tagged_src = src.model_copy(
                        update={"document_id": summary.document_id, "document_name": summary.document}
                    )
                    all_tables.append((src.score, tbl, tagged_src))
        except Exception as exc:
            logger.warning("Cross-doc table retrieval skipped for '%s': %s", summary.document_id, exc)

    if any_table_query and all_tables:
        all_tables.sort(key=lambda pair: -pair[0])
        chosen = all_tables[:2]
        chosen_tables = [t for _, t, _ in chosen]
        chosen_sources = [s.model_copy(update={"rank": i}) for i, (_, _, s) in enumerate(chosen, start=1)]
        blocks = ["DOCUMENT CONTEXT"]
        for idx, tbl in enumerate(chosen_tables, start=1):
            lines = [
                f"SOURCE {idx}",
                f"Source PDF: {tbl.document_name or 'Uploaded PDF'}",
                f"Page: {tbl.page_range or tbl.page_number}",
                f"Table: {tbl.table_number or tbl.table_id}",
            ]
            if tbl.caption:
                lines.append(f"Caption: {tbl.caption}")
            if tbl.markdown:
                lines.append(tbl.markdown)
            blocks.append("\n".join(lines))
        answer = generate_grounded_answer(
            question=(
                f"{request.query}\n\n"
                "In 1-2 simple, beginner-friendly sentences, describe what this table shows and name the source PDF and page number. "
                "Do NOT re-list rows because the full structured table is shown below."
            ),
            document_context="\n\n---\n\n".join(blocks),
            api_key=settings.gemini_api_key,
            model_name=settings.gemini_model,
            timeout_seconds=settings.gemini_timeout_seconds,
            fallback_models=settings.gemini_fallback_model_list,
        )
        return RagChatResponse(
            query=request.query,
            answer=answer,
            sources=chosen_sources,
            tables=chosen_tables,
            images=[],
            retrieved_chunks=len(chosen_tables),
            model=settings.gemini_model,
        )

    # Collect matching parent diagrams across documents when diagram/image query
    matched_images: List[Tuple[float, RagImageAttachment, RagSourceReference, str]] = []
    any_image_query = False
    for summary in target_summaries:
        try:
            img_res = retrieve_images_for_query(
                document_id=summary.document_id,
                query=request.query,
                settings=settings,
                top_k=max(request.top_k, 4),
            )
            if img_res.is_image_query:
                any_image_query = True
                for img, src in zip(img_res.images, img_res.sources):
                    tagged_src = src.model_copy(
                        update={"document_id": summary.document_id, "document_name": summary.document}
                    )
                    matched_images.append((float(img.score or src.score or 0.5), img, tagged_src, img_res.context_text))
        except Exception as exc:
            logger.warning("Cross-doc image retrieval skipped for '%s': %s", summary.document_id, exc)

    # Also gather active-method text chunks across all target documents
    text_candidates: List[SemanticSearchResult] = []
    for summary in target_summaries:
        try:
            s_resp = search_document(
                document_id=summary.document_id,
                request=SemanticSearchRequest(query=request.query, top_k=request.top_k),
                settings=settings,
            )
            text_candidates.extend(
                item for item in s_resp.results if item.text and item.text.strip()
            )
        except Exception as exc:
            logger.warning("Cross-doc search skipped for '%s': %s", summary.document_id, exc)

    text_candidates.sort(key=lambda r: (-r.score, r.document_id, r.chunk_id))
    top_text = [
        item.model_copy(update={"rank": idx})
        for idx, item in enumerate(text_candidates[: request.top_k], start=1)
    ]

    if any_image_query and matched_images:
        matched_images.sort(key=lambda row: -row[0])
        chosen_imgs = [img for _, img, _, _ in matched_images[:4]]
        img_sources = [s.model_copy(update={"rank": i}) for i, (_, _, s, _) in enumerate(matched_images[:4], start=1)]
        explanatory = is_explanatory_diagram_query(request.query)

        context_parts = []
        for idx, img in enumerate(chosen_imgs, start=1):
            lines = [
                f"DIAGRAM {idx}",
                f"Source PDF: {img.document_name or 'Uploaded PDF'}",
                f"Page: {img.page_number}",
                f"Exhibit/Figure: {img.exhibit_label or img.image_id}",
            ]
            if img.caption:
                lines.append(f"Caption: {img.caption}")
            if img.component_labels:
                lines.append("Diagram Components: " + ", ".join(img.component_labels))
            if img.nearby_text:
                lines.append(f"Nearby Context: {img.nearby_text}")
            context_parts.append("\n".join(lines))
        if explanatory and top_text:
            context_parts.append(build_document_context(top_text, doc_names=doc_names))

        prompt_text = (
            f"{request.query}\n\n"
            + (
                "In 1-2 short, simple, beginner-friendly sentences using ONLY the DIAGRAM metadata above, "
                "tell the user which Exhibit/Figure (with its source PDF, caption, and page number) is displayed below. "
                "Because the retrieved diagram above IS a valid match in the document, do NOT say the information is not available."
                if not explanatory
                else "Answer clearly in simple, beginner-friendly English using the retrieved diagram details "
                "and document context. Name the source PDF and page number. Do NOT say you cannot display images, "
                "because the complete diagram is shown alongside your answer."
            )
        )
        answer = generate_grounded_answer(
            question=prompt_text,
            document_context="\n\n---\n\n".join(context_parts),
            api_key=settings.gemini_api_key,
            model_name=settings.gemini_model,
            timeout_seconds=settings.gemini_timeout_seconds,
            fallback_models=settings.gemini_fallback_model_list,
        )
        if not explanatory and answer.strip().lower().startswith("the requested information is not available"):
            first = chosen_imgs[0]
            label = first.caption or first.exhibit_label or first.image_id
            answer = f"Here is {label} (Page {first.page_number}) from {first.document_name or 'the uploaded document'}."
        combined_sources = img_sources + (
            extract_source_references(top_text, doc_names=doc_names) if explanatory else []
        )
        return RagChatResponse(
            query=request.query,
            answer=answer,
            sources=combined_sources,
            tables=[],
            images=chosen_imgs,
            retrieved_chunks=len(chosen_imgs) + (len(top_text) if explanatory else 0),
            model=settings.gemini_model,
        )

    if any_image_query and not matched_images and not top_text:
        return RagChatResponse(
            query=request.query,
            answer=MISSING_IMAGE_REFUSAL_MESSAGE,
            sources=[],
            tables=[],
            images=[],
            retrieved_chunks=0,
            model=settings.gemini_model,
        )

    if not top_text:
        return RagChatResponse(
            query=request.query,
            answer=NO_RELEVANT_CONTEXT_MESSAGE,
            sources=[],
            tables=[],
            images=[],
            retrieved_chunks=0,
            model=settings.gemini_model,
        )

    doc_context = build_document_context(top_text, doc_names=doc_names)
    sources = extract_source_references(top_text, doc_names=doc_names)
    attached_tables = resolve_table_attachments_from_search(top_text, settings=settings, max_tables=2)
    answer = generate_grounded_answer(
        question=request.query,
        document_context=doc_context,
        api_key=settings.gemini_api_key,
        model_name=settings.gemini_model,
        timeout_seconds=settings.gemini_timeout_seconds,
        fallback_models=settings.gemini_fallback_model_list,
    )
    resp = RagChatResponse(
        query=request.query,
        answer=answer,
        sources=sources,
        tables=attached_tables,
        images=[],
        retrieved_chunks=len(top_text),
        model=settings.gemini_model,
    )
    try:
        record_chat_message(
            db_path=settings.sqlite_db_file,
            document_scope="__all__",
            query=request.query,
            answer=answer,
            active_method="cross_document",
            retrieved_chunks=len(top_text),
            model_name=settings.gemini_model,
        )
    except Exception as exc:
        logger.warning("SQLite chat history write skipped: %s", exc)
    return resp


def answer_document_question(
    document_id: str,
    request: RagChatRequest,
    settings: Settings,
) -> RagChatResponse:
    """Execute the multimodal RAG pipeline (single-document or cross-document)."""
    if request.search_all_documents or (request.document_ids and len(request.document_ids) > 1):
        return _answer_across_multiple_documents(request=request, settings=settings)

    active_selection = load_selection_record(settings.chunk_outputs_path, document_id)
    active_method = active_selection.selected_method if active_selection else None
    active_sel_type = active_selection.selection_type if active_selection else None

    # Check structured table retrieval first for explicit table requests
    table_result = retrieve_tables_for_query(
        document_id=document_id,
        query=request.query,
        settings=settings,
    )
    if table_result.is_table_query:
        if table_result.missing_explicit_number:
            logger.info(
                "Table query for '%s' requested missing '%s'; returning grounded refusal.",
                document_id,
                table_result.missing_explicit_number,
            )
            return RagChatResponse(
                query=request.query,
                answer=OUT_OF_DOCUMENT_REFUSAL_MESSAGE,
                sources=[],
                tables=[],
                retrieved_chunks=0,
                model=settings.gemini_model,
            )

        if table_result.tables:
            summary_question = (
                f"{request.query}\n\n"
                "In 1-2 short, simple, beginner-friendly sentences using plain everyday English, "
                "describe what this retrieved table shows and mention its table number/caption and page number. "
                "Do NOT re-list or reconstruct all rows because the full table is displayed separately."
            )
            answer = generate_grounded_answer(
                question=summary_question,
                document_context=table_result.context_text,
                api_key=settings.gemini_api_key,
                model_name=settings.gemini_model,
                timeout_seconds=settings.gemini_timeout_seconds,
                fallback_models=settings.gemini_fallback_model_list,
            )
            logger.info(
                "Table RAG completed for '%s': tables=%d model='%s'",
                document_id,
                len(table_result.tables),
                settings.gemini_model,
            )
            return RagChatResponse(
                query=request.query,
                answer=answer,
                sources=table_result.sources,
                tables=table_result.tables,
                images=[],
                retrieved_chunks=len(table_result.tables),
                model=settings.gemini_model,
                active_chunking_method=active_method,
                selection_type=active_sel_type,
            )

    # Check actual image / diagram component retrieval
    image_result = retrieve_images_for_query(
        document_id=document_id,
        query=request.query,
        settings=settings,
        top_k=max(request.top_k, 5),
    )
    if image_result.is_image_query:
        if not image_result.images:
            logger.info("Image query for '%s' matched no images in document.", document_id)
            return RagChatResponse(
                query=request.query,
                answer=MISSING_IMAGE_REFUSAL_MESSAGE,
                sources=[],
                tables=[],
                images=[],
                retrieved_chunks=0,
                model=settings.gemini_model,
            )

        explanatory = is_explanatory_diagram_query(request.query)
        combined_context = image_result.context_text
        combined_sources = list(image_result.sources)

        # For component/function questions about a diagram, merge active text chunks + complete parent diagram
        if explanatory:
            try:
                text_search = search_document(
                    document_id=document_id,
                    request=SemanticSearchRequest(
                        query=request.query,
                        top_k=request.top_k,
                        chunking_method=request.chunking_method,
                    ),
                    settings=settings,
                )
                extra_text = [r for r in text_search.results if r.text and r.text.strip()]
                if extra_text:
                    combined_context = (
                        f"{image_result.context_text}\n\n---\n\n{build_document_context(extra_text)}"
                    )
                    combined_sources.extend(extract_source_references(extra_text))
            except Exception as exc:
                logger.warning("Supplemental text search skipped during diagram RAG: %s", exc)

        image_summary_question = (
            f"{request.query}\n\n"
            + (
                "In 1-2 short, simple, beginner-friendly sentences using ONLY the image metadata above, "
                "confirm which Exhibit/Figure (caption and page number) is displayed below for the user's request. "
                "Because the matching Exhibit/Figure is already retrieved in SOURCE 1 above, do NOT say the information is not available."
                if not explanatory
                else "Answer in simple, beginner-friendly everyday English using ONLY the diagram metadata, "
                "component labels, captions, and document context above. "
                "Do NOT say you cannot display images, because the complete extracted diagram is shown alongside your answer."
            )
        )
        answer = generate_grounded_answer(
            question=image_summary_question,
            document_context=combined_context,
            api_key=settings.gemini_api_key,
            model_name=settings.gemini_model,
            timeout_seconds=settings.gemini_timeout_seconds,
            fallback_models=settings.gemini_fallback_model_list,
        )
        if not explanatory and answer.strip().lower().startswith("the requested information is not available"):
            first = image_result.images[0]
            label = first.caption or first.exhibit_label or first.image_id
            answer = f"Here is {label} (Page {first.page_number})."
        logger.info(
            "Image RAG completed for '%s': images=%d model='%s'",
            document_id,
            len(image_result.images),
            settings.gemini_model,
        )
        return RagChatResponse(
            query=request.query,
            answer=answer,
            sources=combined_sources,
            tables=[],
            images=image_result.images,
            retrieved_chunks=len(combined_sources),
            model=settings.gemini_model,
            active_chunking_method=active_method,
            selection_type=active_sel_type,
        )

    # Standard Phase 7 semantic search + Phase 8 text RAG pipeline
    search_request = SemanticSearchRequest(
        query=request.query,
        top_k=request.top_k,
        chunking_method=request.chunking_method,
    )
    search_response = search_document(
        document_id=document_id,
        request=search_request,
        settings=settings,
    )

    non_empty_results = [item for item in search_response.results if item.text and item.text.strip()]
    if not non_empty_results:
        logger.info(
            "Phase 8 RAG for '%s': no relevant context retrieved; skipping Gemini call.",
            document_id,
        )
        return RagChatResponse(
            query=request.query,
            answer=NO_RELEVANT_CONTEXT_MESSAGE,
            sources=[],
            tables=[],
            retrieved_chunks=0,
            model=settings.gemini_model,
        )

    document_context = build_document_context(non_empty_results)
    sources = extract_source_references(non_empty_results)
    attached_tables = resolve_table_attachments_from_search(
        non_empty_results, settings=settings, max_tables=2
    )

    answer = generate_grounded_answer(
        question=request.query,
        document_context=document_context,
        api_key=settings.gemini_api_key,
        model_name=settings.gemini_model,
        timeout_seconds=settings.gemini_timeout_seconds,
        fallback_models=settings.gemini_fallback_model_list,
    )

    logger.info(
        "Phase 8 RAG completed for '%s': retrieved=%d tables=%d model='%s'",
        document_id,
        len(non_empty_results),
        len(attached_tables),
        settings.gemini_model,
    )

    resp = RagChatResponse(
        query=request.query,
        answer=answer,
        sources=sources,
        tables=attached_tables,
        retrieved_chunks=len(non_empty_results),
        model=settings.gemini_model,
        active_chunking_method=search_response.active_chunking_method or active_method,
        selection_type=search_response.selection_type or active_sel_type,
    )
    try:
        record_chat_message(
            db_path=settings.sqlite_db_file,
            document_scope=document_id,
            query=request.query,
            answer=answer,
            active_method=resp.active_chunking_method,
            retrieved_chunks=len(non_empty_results),
            model_name=settings.gemini_model,
        )
    except Exception as exc:
        logger.warning("SQLite chat history write skipped: %s", exc)
    return resp
