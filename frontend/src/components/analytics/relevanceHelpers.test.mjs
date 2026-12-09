import test from 'node:test'
import assert from 'node:assert/strict'
import {
  describeCacheBadge,
  formatDurationMs,
  formatEvaluatedTimestamp,
  resolveRerunState,
  sortMethodsForComparison,
} from './relevanceHelpers.ts'

test('sortMethodsForComparison ranks by weighted selection score when evaluation is complete', () => {
  const methods = [
    {
      method_name: 'fixed_size',
      method_label: 'Fixed-size Chunking',
      total_chunks: 10,
      average_chunk_size: 400,
      overall_quality_score: 70.0,
      weighted_selection_score: 65.5,
      sum_ratings: 12,
      max_possible_ratings: 30,
      valid_questions_count: 5,
      total_questions_count: 5,
      context_relevance_score_pct: 60.0,
      status: 'evaluated',
      error_message: null,
      question_results: [],
    },
    {
      method_name: 'semantic',
      method_label: 'Semantic Chunking',
      total_chunks: 8,
      average_chunk_size: 520,
      overall_quality_score: 88.0,
      weighted_selection_score: 84.4,
      sum_ratings: 27,
      max_possible_ratings: 30,
      valid_questions_count: 5,
      total_questions_count: 5,
      context_relevance_score_pct: 80.0,
      status: 'evaluated',
      error_message: null,
      question_results: [],
    },
  ]

  const completeOrder = sortMethodsForComparison(methods, true)
  assert.equal(completeOrder[0].method_name, 'semantic')

  // When comparison is incomplete, preserve structural quality ordering instead of partial relevance
  const methodsWithHigherPartialRelevance = [
    { ...methods[0], weighted_selection_score: 95.0, overall_quality_score: 60.0 },
    { ...methods[1], weighted_selection_score: null, overall_quality_score: 88.0 },
  ]
  const partialOrder = sortMethodsForComparison(methodsWithHigherPartialRelevance, false)
  assert.equal(partialOrder[0].method_name, 'semantic')
  assert.equal(formatDurationMs(420), '420 ms')
  assert.equal(formatDurationMs(1450), '1.45 s')
})

test('resolveRerunState preserves previous completed results when re-run fails or is partial', () => {
  const completedPrev = {
    document_id: 'doc1',
    document_name: 'Guide.pdf',
    evaluated_at: '2026-12-09T10:00:00Z',
    top_k: 3,
    questions: ['Q1'],
    overall_average_relevance_pct: 82.5,
    best_method_by_relevance: 'semantic',
    best_method_label: 'Semantic Chunking',
    best_relevance_score_pct: 91.0,
    status: 'completed',
    warning: null,
    cache_source: 'cached',
    is_stale: false,
    stale_reason: null,
    evaluation_fingerprint: 'abc',
    document_content_hash: 'h1',
    chunking_config_hash: 'h2',
    embedding_model: 'all-MiniLM-L6-v2',
    methodology_version: 'v2.0',
    question_set_version: 'v2.0',
    completed_questions_count: 8,
    total_method_questions_count: 8,
    methods: [],
  }

  const failedIncoming = {
    ...completedPrev,
    status: 'failed',
    overall_average_relevance_pct: null,
    best_method_by_relevance: null,
    best_relevance_score_pct: null,
    warning: 'Gemini 504 timeout',
    cache_source: 'newly_evaluated',
  }

  const res = resolveRerunState(completedPrev, failedIncoming)
  assert.equal(res.nextData.status, 'completed')
  assert.equal(res.nextData.best_relevance_score_pct, 91.0)
  assert.equal(res.preservedWarning, 'Gemini 504 timeout')
})

test('describeCacheBadge distinguishes fresh, cached, stale, and unevaluated states', () => {
  const base = {
    document_id: 'doc1',
    document_name: 'Guide.pdf',
    evaluated_at: '2026-12-09T10:00:00Z',
    top_k: 3,
    questions: [],
    overall_average_relevance_pct: null,
    best_method_by_relevance: null,
    best_method_label: null,
    best_relevance_score_pct: null,
    status: 'completed',
    warning: null,
    cache_source: 'cached',
    is_stale: false,
    stale_reason: null,
    evaluation_fingerprint: null,
    document_content_hash: null,
    chunking_config_hash: null,
    embedding_model: null,
    methodology_version: 'v2.0',
    question_set_version: 'v2.0',
    completed_questions_count: 0,
    total_method_questions_count: 0,
    methods: [],
  }

  assert.equal(describeCacheBadge({ ...base, cache_source: 'cached', is_stale: false }).tone, 'cached')
  assert.equal(describeCacheBadge({ ...base, cache_source: 'newly_evaluated', is_stale: false }).tone, 'fresh')
  assert.equal(describeCacheBadge({ ...base, cache_source: 'cached', is_stale: true }).tone, 'stale')
  assert.equal(describeCacheBadge({ ...base, status: 'not_evaluated', cache_source: 'none' }).tone, 'none')
  assert.equal(formatEvaluatedTimestamp(null), 'Not yet evaluated')
})
