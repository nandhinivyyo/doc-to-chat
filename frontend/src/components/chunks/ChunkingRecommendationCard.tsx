import React from 'react'
import {
  AlertCircle,
  AlertTriangle,
  Award,
  CheckCircle2,
  Database,
  Eye,
  Info,
  Loader2,
} from 'lucide-react'
import type {
  ChunkMethodName,
  ChunkingRecommendation,
  ChunkingSelectionStatusResponse,
} from '../../types/document'

interface ChunkingRecommendationCardProps {
  documentName: string
  recommendation: ChunkingRecommendation
  activeSelection: ChunkingSelectionStatusResponse | null
  isSelecting: boolean
  selectionError: string | null
  onInspectRecommended?: (method: ChunkMethodName) => void
}

export const ChunkingRecommendationCard: React.FC<ChunkingRecommendationCardProps> = ({
  documentName,
  recommendation,
  activeSelection,
  isSelecting,
  selectionError,
  onInspectRecommended,
}) => {
  const isInsufficient = recommendation.status === 'insufficient_evidence'
  const isCloseTie = recommendation.close_tie_detected && !isInsufficient

  const hasActive = Boolean(activeSelection?.has_selection && activeSelection.selected_method)
  const bestMethodLabel =
    (hasActive ? activeSelection?.selected_method_label : null) ??
    recommendation.recommended_method_label ??
    'Unavailable'
  const targetInspectMethod =
    (hasActive ? activeSelection?.selected_method : null) ??
    recommendation.recommended_method ??
    null
  const displayedSelectionScore =
    activeSelection?.weighted_selection_score ??
    activeSelection?.quality_score ??
    recommendation.recommended_score

  const activeStatusLabel = isSelecting
    ? 'Selecting & Indexing Automatically...'
    : activeSelection?.selection_status === 'insufficient_evidence_fallback'
      ? 'Safe Fallback – Automatically Selected for RAG'
      : hasActive && !activeSelection?.is_stale
        ? 'Automatically Selected for RAG'
        : hasActive
          ? 'Updating Active RAG Index...'
          : 'Pending Automatic Selection'

  return (
    <section
      aria-label="Recommended Chunking Method"
      className={`rounded-lg border bg-white p-6 ${
        isInsufficient ? 'border-[#EF8557]' : 'border-[#226192]/45'
      }`}
    >
      <div className="flex flex-col gap-6 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0 flex-1 space-y-4">
          {/* Eyebrow & Status Pills */}
          <div className="flex flex-wrap items-center gap-2">
            <span
              className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 text-xs font-semibold uppercase tracking-wider ${
                isInsufficient
                  ? 'bg-[#EF8557]/15 text-[#9c3e18]'
                  : 'bg-[#226192] text-white'
              }`}
            >
              {isInsufficient ? (
                <AlertCircle className="h-3.5 w-3.5" />
              ) : (
                <Award className="h-3.5 w-3.5 text-[#EF8557]" />
              )}
              {isInsufficient
                ? 'Insufficient Evidence – Safe Fallback Active'
                : 'Recommended Best – Automatically Selected for RAG'}
            </span>

            {isCloseTie && (
              <span className="inline-flex items-center gap-1 rounded border border-[#DEDCD5] bg-[#F8F7F4] px-2.5 py-1 text-xs font-medium text-[#202A33]">
                <Info className="h-3.5 w-3.5 text-[#226192]" />
                Close tie ({recommendation.score_margin.toFixed(1)} pts margin)
              </span>
            )}
          </div>

          {/* Primary Headline & Reason */}
          {!isInsufficient && (bestMethodLabel !== 'Unavailable') ? (
            <div className="space-y-2">
              <h2 className="font-display text-2xl font-semibold text-[#202A33] sm:text-3xl">
                {bestMethodLabel}
              </h2>
              <p className="text-xs font-medium text-[#6D747A]">
                Selected RAG strategy specifically for <span className="text-[#202A33]">{documentName}</span>
                {activeSelection?.selection_basis ? ` · ${activeSelection.selection_basis}` : ''}
              </p>
              <p className="text-sm leading-relaxed text-[#202A33]">
                <span className="font-semibold text-[#226192]">Reason: </span>
                {recommendation.reason}
              </p>
            </div>
          ) : (
            <div className="space-y-2">
              <h2 className="font-display text-2xl font-semibold text-[#202A33]">
                {activeSelection?.selected_method_label ??
                  'Insufficient Evidence for Comparative Ranking'}
              </h2>
              <p className="text-sm leading-relaxed text-[#6D747A]">{recommendation.reason}</p>
            </div>
          )}

          {/* Best Method / Score / Status Summary */}
          <div className="grid grid-cols-1 gap-3 rounded-md border border-[#DEDCD5] bg-[#F8F7F4] p-4 sm:grid-cols-3">
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-wider text-[#6D747A]">
                Best Method
              </p>
              <p className="mt-1 text-sm font-semibold text-[#202A33]">{bestMethodLabel}</p>
            </div>

            <div>
              <p className="text-[11px] font-semibold uppercase tracking-wider text-[#6D747A]">
                {activeSelection?.weighted_selection_score != null ? 'PDF Chunking Selection Score' : 'Score'}
              </p>
              <p className="mt-1 text-sm font-semibold text-[#226192]">
                {displayedSelectionScore !== null && displayedSelectionScore !== undefined
                  ? `${displayedSelectionScore.toFixed(1)}/100`
                  : 'Fallback'}
              </p>
              {activeSelection?.relevance_score != null && activeSelection?.structural_score != null && (
                <p className="mt-0.5 text-[11px] text-[#6D747A]">
                  Rel {activeSelection.relevance_score.toFixed(1)} · Str {activeSelection.structural_score.toFixed(1)}
                </p>
              )}
            </div>

            <div>
              <p className="text-[11px] font-semibold uppercase tracking-wider text-[#6D747A]">
                Status
              </p>
              <div className="mt-1 flex flex-wrap items-center gap-1.5">
                {isSelecting ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-[#226192]" />
                ) : activeSelection?.is_stale ? (
                  <AlertTriangle className="h-3.5 w-3.5 text-[#EF8557]" />
                ) : (
                  <Database className="h-3.5 w-3.5 text-[#1F6E58]" />
                )}
                <span className="text-xs font-semibold text-[#1F6E58]">{activeStatusLabel}</span>
              </div>
            </div>

            {activeSelection && (
              <div className="border-t border-[#DEDCD5] pt-2.5 text-xs text-[#6D747A] sm:col-span-3">
                <span className="font-medium text-[#202A33]">{activeSelection.status_message}</span>
                {hasActive && (
                  <span className="ml-2 text-[#6D747A]">
                    (Index status:{' '}
                    <strong className="text-[#202A33]">{activeSelection.embedding_status}</strong> ·{' '}
                    {activeSelection.active_index_vector_count} vectors)
                  </span>
                )}
              </div>
            )}
          </div>

          {selectionError && (
            <div
              role="alert"
              className="rounded-md border border-[#EF8557] bg-[#EF8557]/10 px-4 py-2.5 text-xs font-medium text-[#9c3e18]"
            >
              {selectionError}
            </div>
          )}

          {/* Read-only Chunk Inspection Action */}
          {targetInspectMethod && onInspectRecommended && (
            <div className="flex flex-wrap items-center gap-3">
              <button
                type="button"
                onClick={() => onInspectRecommended(targetInspectMethod)}
                className="inline-flex min-h-[40px] items-center gap-1.5 rounded-md border border-[#DEDCD5] bg-[#F8F7F4] px-4 py-2 text-xs font-semibold text-[#202A33] transition hover:border-[#226192] hover:bg-white"
              >
                <Eye className="h-3.5 w-3.5 text-[#226192]" />
                Inspect Selected Chunks
              </button>
            </div>
          )}

          {/* Strengths & Limitations */}
          {(recommendation.strengths.length > 0 || recommendation.limitations.length > 0) && (
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              {recommendation.strengths.length > 0 && (
                <div className="rounded-md border border-[#DEDCD5] bg-[#F8F7F4] p-4">
                  <p className="text-xs font-semibold uppercase tracking-wider text-[#226192]">
                    Key Strengths
                  </p>
                  <ul className="mt-2 space-y-1.5 text-xs leading-relaxed text-[#202A33]">
                    {recommendation.strengths.map((item) => (
                      <li key={item} className="flex items-start gap-2">
                        <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#226192]" />
                        <span>{item}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {recommendation.limitations.length > 0 && (
                <div className="rounded-md border border-[#DEDCD5] bg-[#F8F7F4] p-4">
                  <p className="text-xs font-semibold uppercase tracking-wider text-[#6D747A]">
                    Observed Limitations
                  </p>
                  <ul className="mt-2 space-y-1.5 text-xs leading-relaxed text-[#202A33]">
                    {recommendation.limitations.map((item) => (
                      <li key={item} className="flex items-start gap-2">
                        <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#EF8557]" />
                        <span>{item}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}

          <p className="text-xs text-[#6D747A]">{recommendation.evidence_note}</p>
        </div>

        {/* Right Score Card */}
        {!isInsufficient && recommendation.recommended_score !== null && (
          <div className="shrink-0 rounded-md border border-[#DEDCD5] bg-[#F8F7F4] p-5 lg:w-64">
            <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#6D747A]">
              Chunking Quality Score
            </p>
            <p className="mt-1 font-display text-4xl font-semibold text-[#226192]">
              {recommendation.recommended_score.toFixed(1)}
              <span className="ml-1 font-sans text-base font-medium text-[#6D747A]">/100</span>
            </p>

            {recommendation.runner_up_method_label &&
              recommendation.runner_up_score !== null && (
                <div className="mt-4 space-y-2 border-t border-[#DEDCD5] pt-3 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[#6D747A]">Runner-up</span>
                    <span className="text-right font-semibold text-[#202A33]">
                      {recommendation.runner_up_method_label}
                    </span>
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[#6D747A]">Runner-up Score</span>
                    <span className="font-semibold text-[#202A33]">
                      {recommendation.runner_up_score.toFixed(1)}/100
                    </span>
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[#6D747A]">Score Difference</span>
                    <span className="font-semibold text-[#EF8557]">
                      +{recommendation.score_margin.toFixed(1)} pts
                    </span>
                  </div>
                </div>
              )}
          </div>
        )}
      </div>
    </section>
  )
}
