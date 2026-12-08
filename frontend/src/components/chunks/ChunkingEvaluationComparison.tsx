import React, { useState } from 'react'
import { Award, CheckCircle2, ChevronDown, ChevronUp, Eye } from 'lucide-react'
import type { ChunkMethodName, MethodEvaluationResult } from '../../types/document'

interface ChunkingEvaluationComparisonProps {
  methods: MethodEvaluationResult[]
  recommendedMethod: ChunkMethodName | null
  activeMethod: ChunkMethodName | null
  isActiveStale?: boolean
  selectedMethod: ChunkMethodName | 'all_methods'
  onSelectMethod: (method: ChunkMethodName) => void
}

const CRITERION_ORDER = [
  'sentence_integrity',
  'paragraph_integrity',
  'semantic_coherence',
  'context_preservation',
  'chunk_size_consistency',
  'content_coverage',
  'duplication_control',
]

export const ChunkingEvaluationComparison: React.FC<ChunkingEvaluationComparisonProps> = ({
  methods,
  recommendedMethod,
  activeMethod,
  isActiveStale = false,
  selectedMethod,
  onSelectMethod,
}) => {
  const [expandedMethod, setExpandedMethod] = useState<string | null>(null)

  if (methods.length === 0) return null

  return (
    <section
      aria-label="Eight-Method Quality Comparison"
      className="rounded-lg border border-[#DEDCD5] bg-white p-6"
    >
      <div className="flex flex-col gap-2 border-b border-[#DEDCD5] pb-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#226192]">
            Benchmark Results
          </p>
          <h2 className="mt-1 font-display text-2xl font-semibold text-[#202A33]">
            Eight-Method Comparison
          </h2>
          <p className="mt-1 text-xs text-[#6D747A] sm:text-sm">
            Document-specific quality scores across all eight chunking strategies. The highest-scoring method is automatically selected for RAG; expand criteria or inspect any strategy&apos;s chunks below.
          </p>
        </div>
        <span className="self-start rounded border border-[#DEDCD5] bg-[#F8F7F4] px-3 py-1 text-xs font-semibold text-[#202A33] sm:self-auto">
          {methods.length} methods evaluated
        </span>
      </div>

      <div className="mt-5 space-y-3">
        {methods.map((method, index) => {
          const isBest = recommendedMethod === method.method_name
          const isActiveForRag = activeMethod === method.method_name
          const isAutoSelectedBest = isBest && isActiveForRag && !isActiveStale
          const isInspecting = selectedMethod === method.method_name
          const isExpanded = expandedMethod === method.method_name
          const clampedScore = Math.max(0, Math.min(100, method.overall_quality_score))

          return (
            <div
              key={method.method_name}
              className={`rounded-lg border p-5 transition ${
                isActiveForRag
                  ? 'border-[#226192] bg-[#F8F7F4]'
                  : isBest
                    ? 'border-[#EF8557]/70 bg-[#F8F7F4]'
                    : isInspecting
                      ? 'border-[#226192]/50 bg-white'
                      : 'border-[#DEDCD5] bg-white hover:border-[#226192]/40'
              }`}
            >
              <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
                <div className="min-w-0 flex-1 space-y-2.5">
                  {/* Rank, Method Name, Stats & Automatic Status Badges */}
                  <div className="flex flex-wrap items-center gap-2.5">
                    <span className="inline-flex h-6 w-7 items-center justify-center rounded border border-[#DEDCD5] bg-white text-xs font-bold text-[#202A33]">
                      #{index + 1}
                    </span>
                    <h3 className="text-base font-semibold text-[#202A33]">
                      {method.method_label}
                    </h3>

                    {isAutoSelectedBest ? (
                      <span className="inline-flex items-center gap-1.5 rounded bg-[#226192] px-2.5 py-0.5 text-xs font-semibold text-white">
                        <Award className="h-3.5 w-3.5 text-[#EF8557]" />
                        Recommended Best – Automatically Selected for RAG
                      </span>
                    ) : (
                      <>
                        {isBest && (
                          <span className="inline-flex items-center gap-1 rounded bg-[#EF8557]/15 px-2 py-0.5 text-xs font-semibold text-[#b5532a]">
                            <Award className="h-3.5 w-3.5" />
                            Recommended Best
                          </span>
                        )}

                        {isActiveForRag && (
                          <span
                            className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-xs font-semibold ${
                              isActiveStale
                                ? 'bg-[#EF8557]/15 text-[#9c3e18]'
                                : 'bg-[#226192] text-white'
                            }`}
                          >
                            <CheckCircle2 className="h-3.5 w-3.5" />
                            {isActiveStale
                              ? 'Updating Active Index'
                              : 'Automatically Selected for RAG'}
                          </span>
                        )}
                      </>
                    )}

                    <span className="text-xs text-[#6D747A]">
                      <strong className="font-semibold text-[#202A33]">{method.total_chunks}</strong>{' '}
                      chunks · avg{' '}
                      <strong className="font-semibold text-[#202A33]">
                        {Math.round(method.average_chunk_size)}
                      </strong>{' '}
                      chars ({method.minimum_chunk_size}–{method.maximum_chunk_size})
                    </span>
                  </div>

                  {/* Clean Progress Visualization */}
                  <div className="flex items-center gap-4">
                    <div className="h-2.5 flex-1 overflow-hidden rounded-full bg-[#EAE6DE]">
                      <div
                        className={`h-full rounded-full transition-all ${
                          isBest ? 'bg-[#EF8557]' : 'bg-[#226192]'
                        }`}
                        style={{ width: `${clampedScore}%` }}
                      />
                    </div>
                    <span className="w-24 shrink-0 text-right text-sm font-bold text-[#202A33]">
                      {method.overall_quality_score.toFixed(1)}
                      <span className="font-normal text-[#6D747A]"> / 100</span>
                    </span>
                  </div>

                  <p className="text-xs leading-relaxed text-[#6D747A]">
                    {method.evaluation_explanation}
                  </p>
                </div>

                {/* Inspection & Criterion Actions (No manual RAG override buttons) */}
                <div className="flex shrink-0 flex-wrap items-center gap-2 self-start lg:self-center">
                  <button
                    type="button"
                    onClick={() => setExpandedMethod(isExpanded ? null : method.method_name)}
                    className="inline-flex items-center gap-1 rounded-md border border-[#DEDCD5] bg-white px-3 py-2 text-xs font-semibold text-[#202A33] hover:border-[#226192]"
                  >
                    {isExpanded ? (
                      <>
                        Hide Criteria
                        <ChevronUp className="h-3.5 w-3.5" />
                      </>
                    ) : (
                      <>
                        Criterion Details
                        <ChevronDown className="h-3.5 w-3.5" />
                      </>
                    )}
                  </button>

                  <button
                    type="button"
                    onClick={() => onSelectMethod(method.method_name)}
                    className="inline-flex items-center gap-1.5 rounded-md border border-[#DEDCD5] bg-white px-3 py-2 text-xs font-semibold text-[#226192] hover:border-[#226192] hover:bg-[#226192]/5"
                  >
                    <Eye className="h-3.5 w-3.5" />
                    Inspect Chunks
                  </button>
                </div>
              </div>

              {/* Expandable 7-Criterion Details */}
              {isExpanded && (
                <div className="mt-4 grid grid-cols-1 gap-3 border-t border-[#DEDCD5] pt-4 sm:grid-cols-2 lg:grid-cols-3">
                  {CRITERION_ORDER.map((key) => {
                    const crit = method.individual_criterion_scores[key]
                    if (!crit) return null
                    return (
                      <div
                        key={key}
                        className="rounded-md border border-[#DEDCD5] bg-white p-3.5 text-xs"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-[#202A33]">{crit.label}</span>
                          <span className="rounded bg-[#F8F7F4] px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-[#6D747A]">
                            {crit.metric_type} · {Math.round(crit.effective_weight * 100)}%
                          </span>
                        </div>
                        <p className="mt-1.5 font-display text-xl font-semibold text-[#226192]">
                          {crit.available && crit.score !== null
                            ? `${crit.score.toFixed(1)} / 100`
                            : 'Unavailable'}
                        </p>
                        <p className="mt-1 text-xs leading-relaxed text-[#6D747A]">
                          {crit.details}
                        </p>
                      </div>
                    )
                  })}
                </div>
              )}
            </div>
          )
        })}
      </div>
    </section>
  )
}
