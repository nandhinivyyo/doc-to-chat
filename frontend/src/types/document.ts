export interface TextItem {
  content_id: string
  content_type: 'text'
  document: string
  page: number
  content: string
  bbox: number[] | null
  section_heading: string | null
  ocr_used: boolean
  char_count: number
}

export interface TableItem {
  content_id: string
  content_type: 'table'
  document: string
  page: number
  row_count: number
  col_count: number
  headers: string[]
  data: string[][]
  markdown: string
  extractor: 'pymupdf' | 'pdfplumber'
  bbox: number[] | null
}

export interface ImageItem {
  content_id: string
  content_type: 'image'
  document: string
  page: number
  image_id: string
  image_path: string
  image_url: string
  file_name: string
  width: number
  height: number
  format: string
  bbox: number[] | null
  ocr_text: string | null
}

export interface PageMetadata {
  page: number
  width: number
  height: number
  text_items_count: number
  tables_count: number
  images_count: number
  ocr_used: boolean
  ocr_reason: string | null
  char_count: number
  errors: string[]
}

export interface DocumentSummary {
  document_id: string
  document: string
  file_size_bytes: number
  total_pages: number
  text_items: number
  tables: number
  images: number
  ocr_pages: number[]
  ocr_used: boolean
  status: 'completed' | 'completed_with_warnings' | 'failed'
  created_at: string
  errors: string[]
}

export interface DocumentExtractionResponse {
  summary: DocumentSummary
  pages: PageMetadata[]
  text: TextItem[]
  tables: TableItem[]
  images: ImageItem[]
}

export interface DocumentListResponse {
  documents: DocumentSummary[]
}

export interface ClassifiedTextItem {
  content_id: string
  document_id: string
  document_name: string
  page: number
  content_type: 'text'
  text: string
  bbox: number[] | null
  section_heading: string | null
  extraction_method: 'pymupdf' | 'ocr'
  is_boilerplate: boolean
  metadata: Record<string, unknown>
}

export interface ClassifiedTableItem {
  table_id: string
  content_id: string
  document_id: string
  document_name: string
  page: number
  content_type: 'table'
  headers: string[]
  rows: string[][]
  structured_data: Record<string, string>[]
  markdown: string
  bbox: number[] | null
  extraction_method: 'pymupdf' | 'pdfplumber'
  metadata: Record<string, unknown>
}

export interface ClassifiedImageItem {
  image_id: string
  content_id: string
  document_id: string
  document_name: string
  page: number
  content_type: 'image'
  image_path: string
  image_url: string
  image_format: string
  width: number
  height: number
  bbox: number[] | null
  ocr_text: string | null
  is_decorative: boolean
  metadata: Record<string, unknown>
}

export interface ExcludedDuplicateItem {
  raw_content_id: string
  page: number
  matched_table_id: string
  overlap_ratio: number
  reason: string
  text_preview: string
}

export interface ClassificationStats {
  raw_text_items: number
  classified_text_items: number
  clean_text_items: number
  boilerplate_text_items: number
  removed_table_duplicates: number
  raw_tables: number
  classified_tables: number
  refined_tables_count: number
  raw_images: number
  classified_images: number
  content_images: number
  decorative_images: number
}

export interface ClassifiedDocumentResponse {
  document_id: string
  document_name: string
  total_pages: number
  created_at: string
  stats: ClassificationStats
  text: ClassifiedTextItem[]
  tables: ClassifiedTableItem[]
  images: ClassifiedImageItem[]
  excluded_duplicates: ExcludedDuplicateItem[]
}

export type ChunkMethodName =
  | 'fixed_size'
  | 'token_based'
  | 'sentence_based'
  | 'paragraph_based'
  | 'recursive'
  | 'sliding_window'
  | 'semantic'
  | 'structure_section'

export interface ChunkItem {
  chunk_id: string
  document_id: string
  page: number
  content_type: 'text' | 'table' | 'image'
  chunking_method: string
  content: string
  metadata: Record<string, unknown>
}

export interface MethodChunkStats {
  method: string
  label: string
  chunk_count: number
  avg_chunk_length: number
  min_chunk_length: number
  max_chunk_length: number
  total_characters: number
  total_words: number
}

export interface ChunkSummaryResponse {
  document_id: string
  document_name: string
  total_pages: number
  created_at: string
  parameters: Record<string, number>
  method_stats: MethodChunkStats[]
  table_chunks_count: number
  image_chunks_count: number
  warnings: string[]
}

export interface MethodChunksResponse {
  document_id: string
  document_name: string
  method: string
  stats: MethodChunkStats
  chunks: ChunkItem[]
}

export interface TableChunksResponse {
  document_id: string
  document_name: string
  table_chunks_count: number
  tables: ChunkItem[]
}

export interface ImageChunksResponse {
  document_id: string
  document_name: string
  image_chunks_count: number
  images: ChunkItem[]
}

export interface SemanticSearchRequest {
  query: string
  top_k: number
  chunking_method?: string
}

export interface SemanticSearchResult {
  rank: number
  score: number
  chunk_id: string
  document_id: string
  content_type: 'text' | 'table'
  chunking_method: string
  page: number
  section_heading: string | null
  text: string
}

export interface SemanticSearchResponse {
  query: string
  top_k: number
  document_id: string
  chunking_method: string | null
  active_chunking_method?: string | null
  selection_type?: string | null
  model: string
  searched_stores: string[]
  total_candidates: number
  results: SemanticSearchResult[]
}

export interface RagChatRequest {
  query: string
  top_k: number
  search_all_documents?: boolean
  document_ids?: string[]
}

export interface RagSourceReference {
  rank: number
  score: number
  page: number
  chunk_id: string
  content_type: 'text' | 'table' | 'image'
  chunking_method: string
  section_heading: string | null
  document_id?: string | null
  document_name?: string | null
}

export interface RagImageAttachment {
  image_id: string
  image_url: string
  caption: string | null
  exhibit_label: string | null
  page_number: number
  section_heading: string | null
  document_id?: string | null
  document_name?: string | null
  nearby_text: string | null
  ocr_text: string | null
  component_labels?: string[]
  width: number
  height: number
  score: number | null
  match_type: string | null
}

export interface RagTableAttachment {
  table_id: string
  table_number: string | null
  caption: string | null
  page_number: number
  page_range?: string | null
  section_heading: string | null
  document_id?: string | null
  document_name?: string | null
  headers: string[]
  rows: string[][]
  footnotes: string[]
  markdown: string | null
}

export interface RagChatResponse {
  query: string
  answer: string
  sources: RagSourceReference[]
  tables?: RagTableAttachment[]
  images?: RagImageAttachment[]
  retrieved_chunks: number
  model: string
  active_chunking_method?: string | null
  selection_type?: string | null
}

export interface EvaluationWeights {
  sentence_integrity: number
  paragraph_integrity: number
  semantic_coherence: number
  context_preservation: number
  chunk_size_consistency: number
  content_coverage: number
  duplication_control: number
}

export interface CriterionScore {
  name: string
  label: string
  score: number | null
  weight: number
  effective_weight: number
  weighted_contribution: number
  metric_type: 'measurable' | 'heuristic'
  available: boolean
  details: string
}

export interface MethodEvaluationResult {
  document_id: string
  method_name: ChunkMethodName
  method_label: string
  overall_quality_score: number
  individual_criterion_scores: Record<string, CriterionScore>
  total_chunks: number
  average_chunk_size: number
  minimum_chunk_size: number
  maximum_chunk_size: number
  sentence_boundary_violations: number
  paragraph_boundary_violations: number
  duplication_rate: number
  intentional_overlap_rate: number
  content_coverage: number
  unavailable_criteria: string[]
  evaluation_explanation: string
  strengths: string[]
  limitations: string[]
}

export interface ChunkingRecommendation {
  status: 'recommended' | 'close_tie' | 'insufficient_evidence'
  recommended_method: ChunkMethodName | null
  recommended_method_label: string | null
  recommended_score: number | null
  runner_up_method: ChunkMethodName | null
  runner_up_method_label: string | null
  runner_up_score: number | null
  score_margin: number
  close_tie_detected: boolean
  reason: string
  strengths: string[]
  limitations: string[]
  evidence_note: string
}

export interface DocumentChunkingEvaluationResponse {
  document_id: string
  document_name: string
  total_pages: number
  evaluated_at: string
  chunks_fingerprint: string
  weights: EvaluationWeights
  recommendation: ChunkingRecommendation
  methods: MethodEvaluationResult[]
}

export interface ChunkingSelectionRequest {
  selection_type: 'recommended' | 'manual'
  method?: ChunkMethodName | null
  allow_fallback?: boolean
}

export interface ChunkingSelectionStatusResponse {
  document_id: string
  has_selection: boolean
  selected_method: ChunkMethodName | null
  selected_method_label: string | null
  selection_type: 'recommended' | 'manual' | null
  quality_score: number | null
  weighted_selection_score?: number | null
  relevance_score?: number | null
  structural_score?: number | null
  relevance_weight?: number
  structural_weight?: number
  selection_basis?: string | null
  selection_status: 'unselected' | 'active' | 'stale' | 'insufficient_evidence_fallback'
  selected_at: string | null
  evaluation_fingerprint: string | null
  method_chunks_fingerprint: string | null
  active_index_method: ChunkMethodName | null
  active_index_vector_count: number
  embedding_model: string | null
  embedding_dimension: number
  backup_available: boolean
  embedding_status: 'unselected' | 'ready' | 'rebuilt' | 'reused' | 'stale' | 'missing'
  is_stale: boolean
  stale_reason: string | null
  status_message: string
  active_index_path: string | null
}

export interface ChunkingSelectionResponse extends ChunkingSelectionStatusResponse {
  requires_reindexing_on_switch?: boolean
}

export interface ChunkRelevanceRating {
  rank: number
  chunk_id: string
  page: number
  similarity_score: number
  relevance_rating: number | null
  rationale: string | null
  chunk_preview?: string | null
  chunk_relevance_score?: number | null
  cosine_component?: number | null
  coverage_component?: number | null
  contrast_component?: number | null
}

export interface QuestionRelevanceResult {
  question: string
  evaluated_chunks: number
  valid_ratings_count: number
  sum_ratings: number | null
  max_possible_ratings: number
  relevance_score_pct: number | null
  status: 'evaluated' | 'failed' | 'no_chunks'
  error_message: string | null
  chunk_ratings: ChunkRelevanceRating[]
}

export interface MethodRelevanceResult {
  method_name: ChunkMethodName
  method_label: string
  total_chunks: number
  average_chunk_size: number
  overall_quality_score: number
  structural_criterion_scores?: Record<string, CriterionScore>
  sum_ratings: number | null
  max_possible_ratings: number
  valid_questions_count: number
  total_questions_count: number
  context_relevance_score_pct: number | null
  weighted_selection_score?: number | null
  selection_rank?: number | null
  status: 'evaluated' | 'partial' | 'failed'
  error_message: string | null
  question_results: QuestionRelevanceResult[]
}

export interface RelevanceEvaluationRequest {
  questions?: string[] | null
  top_k?: number
  refresh?: boolean
  retry_failed_only?: boolean
  evaluation_mode?: 'fast_local' | 'gemini_llm'
  relevance_weight?: number | null
  structural_weight?: number | null
}

export interface DocumentRelevanceEvaluationResponse {
  document_id: string
  document_name: string
  evaluated_at: string | null
  top_k: number
  questions: string[]
  evaluation_mode?: 'fast_local' | 'gemini_llm'
  evaluation_duration_ms?: number | null
  relevance_weight?: number
  structural_weight?: number
  overall_average_relevance_pct: number | null
  best_method_by_relevance: ChunkMethodName | null
  best_method_label: string | null
  best_relevance_score_pct: number | null
  best_method_by_selection?: ChunkMethodName | null
  best_selection_method_label?: string | null
  best_selection_score?: number | null
  scoring_methodology_note?: string | null
  status: 'completed' | 'partial' | 'failed' | 'not_evaluated'
  warning: string | null
  cache_source: 'cached' | 'newly_evaluated' | 'none'
  is_stale: boolean
  stale_reason: string | null
  evaluation_fingerprint: string | null
  document_content_hash: string | null
  chunking_config_hash: string | null
  embedding_model: string | null
  methodology_version: string
  question_set_version: string
  completed_questions_count: number
  total_method_questions_count: number
  methods: MethodRelevanceResult[]
}

