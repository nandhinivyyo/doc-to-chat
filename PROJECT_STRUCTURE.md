# Project Structure & Module-by-Module Guide

**Intelligent Document-to-Chatbot Pipeline (`Intelligent Document Assistant`)**

This guide documents every module in the project so you can study the architecture from PDF ingestion through multimodal RAG and UI rendering.

---

## 1. High-Level Directory Tree

```text
c:\HCL\USECASE\
├── .env                              # Environment secrets & runtime overrides (GEMINI_API_KEY, etc.)
├── .gitignore                        # Git ignore rules
├── README.md                         # Project overview & quick start
├── PROJECT_STRUCTURE.md              # This module-by-module architecture guide
├── docs/
│   └── PROJECT_DOCUMENTATION.md      # Additional project documentation
│
├── backend/                          # FastAPI + Python multimodal RAG backend
│   ├── requirements.txt              # Python dependencies
│   ├── .env.example                  # Sample backend environment variables
│   ├── app/
│   │   ├── main.py                   # FastAPI entrypoint, lifespan, CORS, router registration
│   │   ├── core/                     # Settings & logging setup
│   │   │   ├── config.py
│   │   │   └── logging_config.py
│   │   ├── api/                      # HTTP REST route handlers
│   │   │   ├── documents.py
│   │   │   ├── chunks.py
│   │   │   ├── embeddings.py
│   │   │   ├── search.py
│   │   │   └── rag.py
│   │   ├── extraction/               # Stage 1: Raw PDF text, tables, images, OCR
│   │   │   ├── pdf_extractor.py
│   │   │   ├── text_extractor.py
│   │   │   ├── table_extractor.py
│   │   │   ├── image_extractor.py
│   │   │   ├── ocr_processor.py
│   │   │   └── storage.py
│   │   ├── classification/           # Stage 2: Cleanup, dedup, table refinement/merging, captions
│   │   │   ├── classifier.py
│   │   │   ├── boilerplate_detector.py
│   │   │   ├── deduplicator.py
│   │   │   ├── table_refiner.py
│   │   │   ├── image_classifier.py
│   │   │   ├── spatial_enricher.py
│   │   │   └── storage.py
│   │   ├── chunking/                 # Stage 3: 8 text chunkers + table/image chunking
│   │   │   ├── pipeline.py
│   │   │   ├── text_chunkers.py
│   │   │   ├── table_chunker.py
│   │   │   ├── image_chunker.py
│   │   │   ├── stats.py
│   │   │   └── storage.py
│   │   ├── embeddings/               # Stage 4a: SentenceTransformer embedding generation
│   │   │   ├── embedder.py
│   │   │   └── pipeline.py
│   │   ├── vectorstore/              # Stage 4b: FAISS vector indexes (text, tables, parent/child images)
│   │   │   ├── faiss_store.py
│   │   │   └── image_index.py
│   │   ├── services/                 # Stage 5-6: Evaluation, auto-selection, search, multimodal RAG, Gemini
│   │   │   ├── chunking_evaluator.py
│   │   │   ├── chunking_selection.py
│   │   │   ├── document_outline.py
│   │   │   ├── semantic_search.py
│   │   │   ├── table_retriever.py
│   │   │   ├── image_retriever.py
│   │   │   ├── context_builder.py
│   │   │   ├── gemini_service.py
│   │   │   └── rag_service.py
│   │   └── schemas/                  # Pydantic request/response & intermediate data models
│   │       ├── document.py
│   │       ├── classification.py
│   │       ├── chunking.py
│   │       ├── evaluation.py
│   │       ├── selection.py
│   │       ├── embeddings.py
│   │       ├── search.py
│   │       ├── outline.py
│   │       └── rag.py
│   └── tests/                        # Pytest automated test suite
│       ├── test_api.py
│       ├── test_extraction.py
│       ├── test_classification.py
│       ├── test_chunking.py
│       ├── test_chunk_visualization_api.py
│       ├── test_chunking_evaluation.py
│       ├── test_chunking_selection.py
│       ├── test_embeddings.py
│       ├── test_semantic_search.py
│       ├── test_table_retrieval.py
│       ├── test_image_retrieval.py
│       ├── test_rag.py
│       ├── test_multimodal_phase_a.py
│       └── test_multimodal_diagrams_multidoc.py
│
└── frontend/                         # React + TypeScript + Tailwind + Vite web application
    ├── index.html
    ├── package.json
    ├── vite.config.ts
    ├── tailwind.config.js
    ├── tsconfig.json
    └── src/
        ├── main.tsx                  # React DOM mount
        ├── App.tsx                   # Hash routing, global state, document switcher
        ├── index.css                 # Tailwind directives & custom theme tokens
        ├── types/
        │   ├── document.ts           # TypeScript interfaces mirroring backend Pydantic schemas
        │   └── navigation.ts         # Navigation & workspace tab types
        ├── services/
        │   └── api.ts                # Typed Fetch API client for all backend endpoints
        ├── pages/                    # Top-level application views
        │   ├── HomePage.tsx
        │   ├── IngestionPage.tsx     # Workspace page
        │   ├── DocumentsPage.tsx     # My Documents library
        │   ├── PdfViewerPage.tsx     # Interactive PDF viewer (pdf.js)
        │   └── AnalyticsPage.tsx     # Document & chunking quality analytics
        └── components/
            ├── layout/               # Navigation shell, header, footer, logo
            │   ├── AppLayout.tsx
            │   ├── AppNavbar.tsx
            │   ├── AppFooter.tsx
            │   └── AppLogo.tsx
            ├── home/                 # Landing page sections
            │   ├── HeroSection.tsx
            │   ├── FeatureGrid.tsx
            │   ├── HowItWorks.tsx
            │   └── RecentDocuments.tsx
            ├── workspace/            # Workspace document summary & quick actions
            │   ├── DocumentOverviewCard.tsx
            │   ├── DocumentQuickActions.tsx
            │   └── WorkspaceEmptyState.tsx
            ├── chunks/               # Chunking Studio (comparison, auto-selected best method, explorer)
            │   ├── ChunkVisualizationPanel.tsx
            │   ├── ChunkingRecommendationCard.tsx
            │   ├── ChunkingEvaluationComparison.tsx
            │   ├── ChunkInspectorModal.tsx
            │   ├── TextChunkCard.tsx
            │   ├── TableChunksView.tsx
            │   └── ImageChunksView.tsx
            ├── chat/                 # Chat supporting components
            │   ├── ChatWelcomeState.tsx
            │   ├── ChatSourceReferences.tsx
            │   └── DocumentContextSidebar.tsx
            ├── analytics/            # Analytics cards & charts
            │   ├── OverviewMetricsStrip.tsx
            │   └── ChunkingQualityAnalytics.tsx
            ├── FileUpload.tsx        # Single/multi-PDF drag-and-drop uploader
            ├── DocumentSummaryCards.tsx
            ├── ExtractionPreview.tsx
            ├── ClassificationPreview.tsx
            ├── PhaseRoadmapBanner.tsx
            ├── RagChatbotPanel.tsx   # AI Chat UI + Current PDF / All PDFs scope toggle
            ├── RagTableCard.tsx      # Structured HTML table renderer in chat
            ├── RagImageGallery.tsx   # Diagram/image gallery with component pills in chat
            ├── MarkdownMessage.tsx   # Markdown answer formatting
            └── SemanticSearchPanel.tsx # Semantic similarity search over selected chunks or tables
```

*(Runtime data directories created beside `backend/` and `frontend/`: `data/pdfs/`, `extracted_data/`, `chunk_outputs/`, `vector_store/`.)*

---

## 2. End-to-End Processing Flow

1. **Upload & Deduplicate (`POST /api/documents/upload`)**: Checks SHA-256 hash to avoid duplicate reprocessing, then runs extraction, classification, 8-method chunking, evaluation, automatic best-method FAISS indexing, and image indexing.
2. **Extraction (`backend/app/extraction/`)**: Extracts text blocks, detects tables (`pymupdf`), crops/composites diagrams and `/SMask` images (`image_extractor.py`), and falls back to RapidOCR (`ocr_processor.py`) on scanned pages.
3. **Classification (`backend/app/classification/`)**: Removes repeated headers/footers, filters table-duplicate text, refines & merges multi-page tables (`table_refiner.py`), separates content diagrams from logos (`image_classifier.py`), and binds captions/sections (`spatial_enricher.py`).
4. **Chunking (`backend/app/chunking/`)**: Builds text chunks using all 8 chunking strategies plus intact table chunks and enriched image chunks.
5. **Evaluation & Auto-Selection (`backend/app/services/`)**: Scores all 8 strategies on the uploaded document (`chunking_evaluator.py`) and automatically selects the highest-scoring method (`auto_select_best_chunking_method` in `chunking_selection.py`), synchronizing the document's `active_text` FAISS index.
6. **Retrieval & Multimodal RAG (`backend/app/services/rag_service.py`)**: Routes queries across structured tables (`table_retriever.py`), parent-child diagrams (`image_retriever.py`), active-method semantic search (`semantic_search.py`), or cross-document search (`POST /api/documents/chat`), and sends grounded context to Gemini (`gemini_service.py`).

---

## 3. Backend Modules Explained

### A. Core & Entrypoint
- [main.py](file:///c:/HCL/USECASE/backend/app/main.py): Creates the FastAPI `app`, configures CORS, runs storage directory startup checks, registers the 5 routers (`documents`, `chunks`, `embeddings`, `search`, `rag`), and exposes `/api/health`.
- [config.py](file:///c:/HCL/USECASE/backend/app/core/config.py): Defines `Settings` via `pydantic-settings` loading `.env` (storage directories, `embedding_model_name`, `gemini_model`, fallback models, upload limits, OCR config).
- [logging_config.py](file:///c:/HCL/USECASE/backend/app/core/logging_config.py): Configures application-wide log formatting and log level.

### B. API Layer (`backend/app/api/`)
- [documents.py](file:///c:/HCL/USECASE/backend/app/api/documents.py): Handles PDF uploads (`POST /api/documents/upload`, including SHA-256 duplicate reuse), document listing (`GET /api/documents`), raw PDF streaming (`GET /api/documents/{document_id}/pdf`), extracted image serving, extraction metadata, classification triggers/results, and outlines.
- [chunks.py](file:///c:/HCL/USECASE/backend/app/api/chunks.py): Triggers 8-method chunking (`POST /api/documents/{document_id}/chunk`), exposes all chunks/methods/tables/images (`/chunks`, `/chunks/summary`, `/chunks/tables`, `/chunks/images`), computes 8-method evaluation (`/chunking/evaluation`), and serves active auto-selected chunking status (`/chunking/selection`).
- [embeddings.py](file:///c:/HCL/USECASE/backend/app/api/embeddings.py): Triggers FAISS embedding generation (`/embeddings/generate`) and returns vector store summaries (`/embeddings/summary`).
- [search.py](file:///c:/HCL/USECASE/backend/app/api/search.py): Runs FAISS cosine similarity search (`POST /api/documents/{document_id}/search`) without invoking the LLM.
- [rag.py](file:///c:/HCL/USECASE/backend/app/api/rag.py): Exposes single-document multimodal Q&A (`POST /api/documents/{document_id}/chat`) and cross-document Q&A (`POST /api/documents/chat`).

### C. Extraction Stage (`backend/app/extraction/`)
- [pdf_extractor.py](file:///c:/HCL/USECASE/backend/app/extraction/pdf_extractor.py): Main orchestrator (`extract_pdf_document`) computing file SHA-256 and iterating pages with both PyMuPDF and `pdfplumber`.
- [text_extractor.py](file:///c:/HCL/USECASE/backend/app/extraction/text_extractor.py): Extracts reading-order text blocks and assesses whether a page needs OCR.
- [table_extractor.py](file:///c:/HCL/USECASE/backend/app/extraction/table_extractor.py): Extracts structured tables via PyMuPDF with `pdfplumber` fallback, normalizes cells/PUA bullets, unwraps 1-cell banners, and formats Markdown.
- [image_extractor.py](file:///c:/HCL/USECASE/backend/app/extraction/image_extractor.py): Composites `/SMask` transparent overlays onto white backgrounds, clusters related vectors + rasters + caption anchors into complete parent diagrams (`is_composite_diagram`), extracts diagram component labels, and filters solid/tiny artifacts.
- [ocr_processor.py](file:///c:/HCL/USECASE/backend/app/extraction/ocr_processor.py): Provides RapidOCR fallback for scanned PDF pages and cropped image text.
- [storage.py](file:///c:/HCL/USECASE/backend/app/extraction/storage.py): Saves and loads raw extraction JSON files and document summaries on disk.

### D. Classification & Refinement Stage (`backend/app/classification/`)
- [classifier.py](file:///c:/HCL/USECASE/backend/app/classification/classifier.py): Orchestrates Phase 3 cleanup (`classify_document`), writing `classified/{document_id}.json`.
- [boilerplate_detector.py](file:///c:/HCL/USECASE/backend/app/classification/boilerplate_detector.py): Flags recurring running headers, footers, and page numbers (`is_boilerplate`).
- [deduplicator.py](file:///c:/HCL/USECASE/backend/app/classification/deduplicator.py): Removes raw text blocks whose text duplicates table cell content so prose chunks do not repeat table data.
- [table_refiner.py](file:///c:/HCL/USECASE/backend/app/classification/table_refiner.py): Compares raw vs `pdfplumber` tables (with bounded retry `_reextract_plumber_bounded` for open page-break borders and row completeness guard) and runs `merge_multipage_tables` across consecutive pages (including across intervening prose) using structural column signatures and bounding-box alignment.
- [image_classifier.py](file:///c:/HCL/USECASE/backend/app/classification/image_classifier.py): Distinguishes meaningful content figures/diagrams from decorative logos and small banners.
- [spatial_enricher.py](file:///c:/HCL/USECASE/backend/app/classification/spatial_enricher.py): Associates each table and image with its nearest caption (`Exhibit A`, `Table 1`, etc.), `section_heading`, footnotes, and nearby context.
- [storage.py](file:///c:/HCL/USECASE/backend/app/classification/storage.py): Reads and writes classified JSON documents.

### E. Chunking Stage (`backend/app/chunking/`)
- [pipeline.py](file:///c:/HCL/USECASE/backend/app/chunking/pipeline.py): Coordinates chunk generation across all 8 text strategies plus table and image chunks (`chunk_document`).
- [text_chunkers.py](file:///c:/HCL/USECASE/backend/app/chunking/text_chunkers.py): Implements all 8 chunking methods: `fixed_size`, `token_based`, `sentence_based`, `paragraph_based`, `recursive`, `sliding_window`, `semantic`, and `structure_section`.
- [table_chunker.py](file:///c:/HCL/USECASE/backend/app/chunking/table_chunker.py): Creates one self-contained chunk per logical/merged table preserving headers, rows, and `page_range`.
- [image_chunker.py](file:///c:/HCL/USECASE/backend/app/chunking/image_chunker.py): Creates searchable text descriptors (`ImageChunksResponse`) per content image combining caption, exhibit label, OCR, component labels, and nearby context.
- [stats.py](file:///c:/HCL/USECASE/backend/app/chunking/stats.py): Computes chunk counts, average length, min/max characters, and timing stats.
- [storage.py](file:///c:/HCL/USECASE/backend/app/chunking/storage.py): Persists per-method chunk files and `summary.json` under `chunk_outputs/`.

### F. Embeddings & Vector Store (`backend/app/embeddings/`, `backend/app/vectorstore/`)
- [embedder.py](file:///c:/HCL/USECASE/backend/app/embeddings/embedder.py): Loads the `sentence-transformers/all-MiniLM-L6-v2` model once and produces normalized 384-dimensional embeddings.
- [pipeline.py](file:///c:/HCL/USECASE/backend/app/embeddings/pipeline.py): Generates FAISS indexes per document (`vector_store/{document_id}/`).
- [faiss_store.py](file:///c:/HCL/USECASE/backend/app/vectorstore/faiss_store.py): Builds, saves, and searches `IndexFlatIP` cosine similarity indexes alongside JSON chunk metadata.
- [image_index.py](file:///c:/HCL/USECASE/backend/app/vectorstore/image_index.py): Builds both parent diagram FAISS index (`images/index.faiss`) and child component-label FAISS index (`images/children/index.faiss`) linking individual diagram parts back to parent exhibits.

### G. Services & Schemas (`backend/app/services/`, `backend/app/schemas/`)
- [chunking_evaluator.py](file:///c:/HCL/USECASE/backend/app/services/chunking_evaluator.py): Evaluates all 8 chunking methods on retrieval/structure quality metrics and identifies the recommended winner.
- [chunking_selection.py](file:///c:/HCL/USECASE/backend/app/services/chunking_selection.py): Persists the selected chunking method, implements `auto_select_best_chunking_method`, and keeps `active_text/index.faiss` synchronized.
- [semantic_search.py](file:///c:/HCL/USECASE/backend/app/services/semantic_search.py): Searches `active_text` (or `tables`) via FAISS cosine similarity.
- [table_retriever.py](file:///c:/HCL/USECASE/backend/app/services/table_retriever.py): Handles exact table number/caption/context table queries plus `resolve_table_attachments_from_search` so row/cell questions also attach the full merged table.
- [image_retriever.py](file:///c:/HCL/USECASE/backend/app/services/image_retriever.py): Retrieves specific matching diagrams by exhibit label, caption, component labels, or parent-child FAISS similarity without pulling unrelated exhibits.
- [context_builder.py](file:///c:/HCL/USECASE/backend/app/services/context_builder.py): Formats top retrieved chunks into structured prompts and extracts `RagSourceReference` citations.
- [gemini_service.py](file:///c:/HCL/USECASE/backend/app/services/gemini_service.py): Calls Google Gemini (`google-genai`) with `GROUNDING_SYSTEM_INSTRUCTION` (beginner-friendly English, strict document grounding, model fallback chain).
- [rag_service.py](file:///c:/HCL/USECASE/backend/app/services/rag_service.py): Unified multimodal RAG coordinator handling table queries, diagram/component queries, active-method text queries, and cross-document search (`_answer_across_multiple_documents`).
- [document_outline.py](file:///c:/HCL/USECASE/backend/app/services/document_outline.py): Builds navigable document sections and heading outlines.
- **`backend/app/schemas/`**: Typed Pydantic v2 contracts shared between API endpoints, pipeline storage, and tests.

---

## 4. Frontend Modules Explained (`frontend/src/`)

- [main.tsx](file:///c:/HCL/USECASE/frontend/src/main.tsx) & [App.tsx](file:///c:/HCL/USECASE/frontend/src/App.tsx): Root router (`#home`, `#workspace`, `#documents`, `#viewer/<id>`, `#chunking`, `#chat`, `#analytics`), manages document list state, sequential batch PDF uploads, and global active document selection.
- [api.ts](file:///c:/HCL/USECASE/frontend/src/services/api.ts) & [document.ts](file:///c:/HCL/USECASE/frontend/src/types/document.ts): Typed fetch wrappers for every backend endpoint and matching TypeScript interfaces.
- **Pages (`frontend/src/pages/`)**:
  - [HomePage.tsx](file:///c:/HCL/USECASE/frontend/src/pages/HomePage.tsx): Landing overview with quick upload CTA and recent documents.
  - [IngestionPage.tsx](file:///c:/HCL/USECASE/frontend/src/pages/IngestionPage.tsx): Document processing workspace showing summary cards, extraction/classification previews, and quick actions.
  - [DocumentsPage.tsx](file:///c:/HCL/USECASE/frontend/src/pages/DocumentsPage.tsx): Library view of all uploaded PDFs with status and actions.
  - [PdfViewerPage.tsx](file:///c:/HCL/USECASE/frontend/src/pages/PdfViewerPage.tsx): Interactive `pdfjs-dist` PDF reader supporting deep links to exact cited page numbers.
  - [AnalyticsPage.tsx](file:///c:/HCL/USECASE/frontend/src/pages/AnalyticsPage.tsx): Document overview metrics and 8-method chunking quality analytics charts (`recharts`).
- **Chunking Studio (`frontend/src/components/chunks/`)**:
  - [ChunkVisualizationPanel.tsx](file:///c:/HCL/USECASE/frontend/src/components/chunks/ChunkVisualizationPanel.tsx): Main Chunking Studio view combining the auto-selected recommendation card, 8-method comparison, and filterable chunk explorer (`All`, `Text`, `Tables`, `Images`).
  - [ChunkingRecommendationCard.tsx](file:///c:/HCL/USECASE/frontend/src/components/chunks/ChunkingRecommendationCard.tsx) & [ChunkingEvaluationComparison.tsx](file:///c:/HCL/USECASE/frontend/src/components/chunks/ChunkingEvaluationComparison.tsx): Displays evaluation scores, rankings, and `"Recommended Best – Automatically Selected for RAG"` status.
  - [TextChunkCard.tsx](file:///c:/HCL/USECASE/frontend/src/components/chunks/TextChunkCard.tsx), [ChunkInspectorModal.tsx](file:///c:/HCL/USECASE/frontend/src/components/chunks/ChunkInspectorModal.tsx), [TableChunksView.tsx](file:///c:/HCL/USECASE/frontend/src/components/chunks/TableChunksView.tsx), [ImageChunksView.tsx](file:///c:/HCL/USECASE/frontend/src/components/chunks/ImageChunksView.tsx): Visualizers for text passages, complete multi-page HTML tables (`Complete Table (Pages X–Y)`), and parent diagrams with component pills.
- **Chat & Semantic Search (`frontend/src/components/`)**:
  - [RagChatbotPanel.tsx](file:///c:/HCL/USECASE/frontend/src/components/RagChatbotPanel.tsx): Conversational UI with `Current PDF` vs `All PDFs (N)` toggle, Top-K selector, immediate `Clear Chat`, Markdown replies (`MarkdownMessage.tsx`), clickable citations (`ChatSourceReferences.tsx`), inline HTML tables (`RagTableCard.tsx`), and diagram gallery (`RagImageGallery.tsx`).
  - [SemanticSearchPanel.tsx](file:///c:/HCL/USECASE/frontend/src/components/SemanticSearchPanel.tsx): Direct FAISS vector search over **Selected Chunk (<Method>) Only** or **Tables Only**.

---

## 5. Suggested Study Order (Module by Module)

If you want to learn the codebase cleanly from top to bottom, read the modules in this sequence:

1. **Configuration & Routing**: [config.py](file:///c:/HCL/USECASE/backend/app/core/config.py) -> [main.py](file:///c:/HCL/USECASE/backend/app/main.py) -> [documents.py](file:///c:/HCL/USECASE/backend/app/api/documents.py)
2. **PDF Extraction**: [pdf_extractor.py](file:///c:/HCL/USECASE/backend/app/extraction/pdf_extractor.py) -> [text_extractor.py](file:///c:/HCL/USECASE/backend/app/extraction/text_extractor.py) -> [table_extractor.py](file:///c:/HCL/USECASE/backend/app/extraction/table_extractor.py) -> [image_extractor.py](file:///c:/HCL/USECASE/backend/app/extraction/image_extractor.py)
3. **Classification & Multi-Page Table Merging**: [classifier.py](file:///c:/HCL/USECASE/backend/app/classification/classifier.py) -> [table_refiner.py](file:///c:/HCL/USECASE/backend/app/classification/table_refiner.py) -> [spatial_enricher.py](file:///c:/HCL/USECASE/backend/app/classification/spatial_enricher.py)
4. **8-Method Chunking & Evaluation**: [text_chunkers.py](file:///c:/HCL/USECASE/backend/app/chunking/text_chunkers.py) -> [pipeline.py](file:///c:/HCL/USECASE/backend/app/chunking/pipeline.py) -> [chunking_evaluator.py](file:///c:/HCL/USECASE/backend/app/services/chunking_evaluator.py) -> [chunking_selection.py](file:///c:/HCL/USECASE/backend/app/services/chunking_selection.py)
5. **Embeddings & FAISS Vector Stores**: [embedder.py](file:///c:/HCL/USECASE/backend/app/embeddings/embedder.py) -> [faiss_store.py](file:///c:/HCL/USECASE/backend/app/vectorstore/faiss_store.py) -> [image_index.py](file:///c:/HCL/USECASE/backend/app/vectorstore/image_index.py)
6. **Retrieval & Grounded Gemini RAG**: [semantic_search.py](file:///c:/HCL/USECASE/backend/app/services/semantic_search.py) -> [table_retriever.py](file:///c:/HCL/USECASE/backend/app/services/table_retriever.py) -> [image_retriever.py](file:///c:/HCL/USECASE/backend/app/services/image_retriever.py) -> [rag_service.py](file:///c:/HCL/USECASE/backend/app/services/rag_service.py) -> [gemini_service.py](file:///c:/HCL/USECASE/backend/app/services/gemini_service.py)
7. **Frontend Integration**: [document.ts](file:///c:/HCL/USECASE/frontend/src/types/document.ts) -> [api.ts](file:///c:/HCL/USECASE/frontend/src/services/api.ts) -> [App.tsx](file:///c:/HCL/USECASE/frontend/src/App.tsx) -> [ChunkVisualizationPanel.tsx](file:///c:/HCL/USECASE/frontend/src/components/chunks/ChunkVisualizationPanel.tsx) -> [RagChatbotPanel.tsx](file:///c:/HCL/USECASE/frontend/src/components/RagChatbotPanel.tsx) -> [SemanticSearchPanel.tsx](file:///c:/HCL/USECASE/frontend/src/components/SemanticSearchPanel.tsx)
8. **Automated Verification**: Start with [test_multimodal_diagrams_multidoc.py](file:///c:/HCL/USECASE/backend/tests/test_multimodal_diagrams_multidoc.py) and [test_rag.py](file:///c:/HCL/USECASE/backend/tests/test_rag.py) in `backend/tests/`.
