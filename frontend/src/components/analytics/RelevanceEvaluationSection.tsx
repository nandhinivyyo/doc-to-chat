import { useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertCircle,
  AlertTriangle,
  Award,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  Database,
  Info,
  Loader2,
  Play,
  RefreshCw,
  RotateCcw,
  SlidersHorizontal,
  Sparkles,
  X,
} from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import {
  getChunkingRelevanceEvaluation,
  runChunkingRelevanceEvaluation,
} from '../../services/api'
import type {
  ChunkMethodName,
  DocumentRelevanceEvaluationResponse,
  MethodRelevanceResult,
} from '../../types/document'
import {
  describeCacheBadge,
  formatDurationMs,
  formatEvaluatedTimestamp,
  resolveRerunState,
  sortMethodsForComparison,
} from './relevanceHelpers'

interface RelevanceEvaluationSectionProps {
  documentId: string | null
  documentName?: string | null
  onSelectInspectMethod?: (method: ChunkMethodName) => void
  onEvaluationCompleted?: () => void
}

function scoreBadgeClass(score: number | null | undefined): string {
  if (score === null || score === undefined) return 'border-[#DEDCD5] bg-[#F8F7F4] text-[#6D747A]'
  if (score >= 70) return 'border-emerald-200 bg-emerald-50 text-emerald-800'
  if (score >= 50) return 'border-[#226192]/30 bg-[#226192]/10 text-[#226192]'
  if (score >= 30) return 'border-[#EF8557]/40 bg-[#EF8557]/10 text-[#9c3e18]'
  return 'border-rose-200 bg-rose-50 text-rose-800'
}

function cacheBadgeClasses(tone: 'cached' | 'fresh' | 'stale' | 'none'): string {
  switch (tone) {
    case 'fresh':
      return 'border-emerald-200 bg-emerald-50 text-emerald-800'
    case 'cached':
      return 'border-[#226192]/30 bg-[#226192]/10 text-[#226192]'
    case 'stale':
      return 'border-[#EF8557]/60 bg-[#EF8557]/15 text-[#9c3e18]'
    default:
      return 'border-[#DEDCD5] bg-[#F8F7F4] text-[#6D747A]'
  }
}

export function RelevanceEvaluationSection({
  documentId,
  documentName,
  onSelectInspectMethod,
  onEvaluationCompleted,
}: RelevanceEvaluationSectionProps) {
  const [data, setData] = useState<DocumentRelevanceEvaluationResponse | null>(null)
  const [defaultQuestions, setDefaultQuestions] = useState<string[]>([])
  const [questionsText, setQuestionsText] = useState<string>('')
  const [topK, setTopK] = useState<number>(3)
  const [relevancePctWeight, setRelevancePctWeight] = useState<number>(45)
  const [structuralPctWeight, setStructuralPctWeight] = useState<number>(55)
  const [isLoading, setIsLoading] = useState<boolean>(false)
  const [isRunning, setIsRunning] = useState<boolean>(false)
  const [isRetryingFailed, setIsRetryingFailed] = useState<boolean>(false)
  const [requestError, setRequestError] = useState<string | null>(null)
  const [rerunNotice, setRerunNotice] = useState<string | null>(null)
  const [expandedMethod, setExpandedMethod] = useState<ChunkMethodName | null>(null)
  const [showConfig, setShowConfig] = useState<boolean>(false)
  const detailPanelRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    if (!documentId) {
      setData(null)
      setDefaultQuestions([])
      setQuestionsText('')
      setRequestError(null)
      setRerunNotice(null)
      setExpandedMethod(null)
      return
    }

    let cancelled = false
    setIsLoading(true)
    setRequestError(null)
    setRerunNotice(null)
    setExpandedMethod(null)

    getChunkingRelevanceEvaluation(documentId)
      .then((res) => {
        if (cancelled) return
        setData(res)
        setDefaultQuestions(res.questions)
        setQuestionsText(res.questions.join('\n'))
        setTopK(res.top_k || 3)
        if (res.relevance_weight !== undefined && res.structural_weight !== undefined) {
          setRelevancePctWeight(Math.round(res.relevance_weight * 100))
          setStructuralPctWeight(Math.round(res.structural_weight * 100))
        }
        const initialFocus = res.best_method_by_selection || res.best_method_by_relevance
        if (initialFocus) {
          setExpandedMethod(initialFocus)
        } else if (res.methods.length > 0) {
          setExpandedMethod(res.methods[0].method_name)
        }
      })
      .catch((err) => {
        if (cancelled) return
        setRequestError(
          err instanceof Error
            ? err.message
            : 'Unable to load saved PDF evaluation results.',
        )
      })
      .finally(() => {
        if (!cancelled) setIsLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [documentId])

  const parsedQuestions = useMemo(
    () =>
      questionsText
        .split('\n')
        .map((q) => q.trim())
        .filter((q) => q.length > 0),
    [questionsText],
  )

  const handleRelevanceWeightChange = (val: number) => {
    const clamped = Math.max(0, Math.min(100, val))
    setRelevancePctWeight(clamped)
    setStructuralPctWeight(100 - clamped)
  }

  const handleRunEvaluation = async () => {
    if (!documentId) return
    if (parsedQuestions.length === 0) {
      setRequestError('Please enter at least one evaluation question before running.')
      return
    }

    setIsRunning(true)
    setRequestError(null)
    setRerunNotice(null)
    try {
      const res = await runChunkingRelevanceEvaluation(documentId, {
        questions: parsedQuestions,
        top_k: topK,
        refresh: true,
        retry_failed_only: false,
        evaluation_mode: 'fast_local',
        relevance_weight: relevancePctWeight / 100,
        structural_weight: structuralPctWeight / 100,
      })
      const { nextData, preservedWarning } = resolveRerunState(data, res)
      setData(nextData)
      setRerunNotice(preservedWarning)
      const winnerFocus = nextData.best_method_by_selection || nextData.best_method_by_relevance
      if (winnerFocus) {
        setExpandedMethod(winnerFocus)
      } else if (nextData.methods.length > 0) {
        setExpandedMethod(nextData.methods[0].method_name)
      }
      if (res.status === 'completed') {
        onEvaluationCompleted?.()
      }
    } catch (err) {
      setRequestError(
        err instanceof Error
          ? err.message
          : 'Failed to run PDF chunking evaluation.',
      )
    } finally {
      setIsRunning(false)
    }
  }

  const handleRetryFailed = async () => {
    if (!documentId) return
    setIsRetryingFailed(true)
    setRequestError(null)
    setRerunNotice(null)
    try {
      const res = await runChunkingRelevanceEvaluation(documentId, {
        questions: parsedQuestions.length > 0 ? parsedQuestions : data?.questions,
        top_k: data?.top_k || topK,
        refresh: false,
        retry_failed_only: true,
        evaluation_mode: data?.evaluation_mode || 'fast_local',
        relevance_weight: relevancePctWeight / 100,
        structural_weight: structuralPctWeight / 100,
      })
      setData(res)
      const winnerFocus = res.best_method_by_selection || res.best_method_by_relevance
      if (winnerFocus) {
        setExpandedMethod(winnerFocus)
      } else if (res.methods.length > 0) {
        setExpandedMethod(res.methods[0].method_name)
      }
      if (res.status === 'completed') {
        onEvaluationCompleted?.()
      }
    } catch (err) {
      setRequestError(
        err instanceof Error
          ? err.message
          : 'Failed to retry incomplete evaluations.',
      )
    } finally {
      setIsRetryingFailed(false)
    }
  }

  const handleResetDefaults = () => {
    if (defaultQuestions.length > 0) {
      setQuestionsText(defaultQuestions.join('\n'))
    }
    setTopK(3)
    setRelevancePctWeight(45)
    setStructuralPctWeight(55)
    setRequestError(null)
  }

  const isComparisonComplete = data?.status === 'completed'

  const sortedMethods = useMemo<MethodRelevanceResult[]>(() => {
    if (!data?.methods?.length) return []
    return sortMethodsForComparison(data.methods, Boolean(isComparisonComplete))
  }, [data, isComparisonComplete])

  const activeWinnerMethod =
    data?.best_method_by_selection ?? data?.best_method_by_relevance ?? null

  const chartData = useMemo(
    () =>
      sortedMethods.map((m) => ({
        method: m.method_name,
        label: m.method_label.replace(' Chunking', ''),
        fullLabel: m.method_label,
        selectionScore: m.weighted_selection_score ?? 0,
        relevanceScore: m.context_relevance_score_pct ?? 0,
        structuralScore: m.overall_quality_score,
        hasValidScore: (m.weighted_selection_score ?? m.context_relevance_score_pct) !== null,
        isBest: isComparisonComplete && m.method_name === activeWinnerMethod,
      })),
    [sortedMethods, activeWinnerMethod, isComparisonComplete],
  )

  const selectedMethodDetail = useMemo(
    () =>
      expandedMethod
        ? sortedMethods.find((m) => m.method_name === expandedMethod) ?? null
        : null,
    [sortedMethods, expandedMethod],
  )

  const handleToggleMethodDetails = (methodName: ChunkMethodName) => {
    setExpandedMethod((curr) => {
      const next = curr === methodName ? null : methodName
      if (next !== null) {
        window.setTimeout(() => {
          detailPanelRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
        }, 40)
      }
      return next
    })
  }

  const cacheBadge = useMemo(
    () => (data ? describeCacheBadge(data) : { label: 'Not Evaluated', tone: 'none' as const }),
    [data],
  )

  const busy = isRunning || isRetryingFailed

  if (!documentId) {
    return null
  }

  const displayPdfName = documentName || data?.document_name || 'Selected PDF'
  const effectiveRelPct = data?.relevance_weight !== undefined ? Math.round(data.relevance_weight * 100) : relevancePctWeight
  const effectiveStrPct = data?.structural_weight !== undefined ? Math.round(data.structural_weight * 100) : structuralPctWeight

  return (
    <section
      aria-label="PDF Chunking Selection Score Evaluation Matrix"
      className="space-y-6 rounded-lg border border-[#DEDCD5] bg-white p-6"
    >
      {/* Header & Persistence Metadata */}
      <div className="flex flex-col gap-4 border-b border-[#DEDCD5] pb-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#226192]">
              PDF-Wise Weighted Strategy Selection
            </p>
            {data && (
              <span
                className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${cacheBadgeClasses(cacheBadge.tone)}`}
              >
                <Database className="h-3 w-3" />
                {cacheBadge.label}
              </span>
            )}
            {data && data.evaluated_at && (
              <span className="inline-flex items-center gap-1 text-[11px] text-[#6D747A]">
                <Clock className="h-3 w-3" />
                Last evaluated: {formatEvaluatedTimestamp(data.evaluated_at)}
                {data.evaluation_duration_ms !== null && data.evaluation_duration_ms !== undefined
                  ? ` (${formatDurationMs(data.evaluation_duration_ms)})`
                  : ''}
              </span>
            )}
          </div>
          <h2 className="font-display text-2xl font-semibold text-[#202A33]">
            PDF Chunking Selection Score — {displayPdfName}
          </h2>
          <p className="max-w-3xl text-xs leading-relaxed text-[#6D747A] sm:text-sm">
            Evaluates all eight chunking methods specifically for this PDF combining{' '}
            <strong className="text-[#202A33]">{effectiveRelPct}% Context Relevance</strong> (Top-{topK} retrieval across {parsedQuestions.length} representative questions) and{' '}
            <strong className="text-[#202A33]">{effectiveStrPct}% Structural Quality</strong> (all seven structural metrics), then automatically binds the highest-scoring method to FAISS & RAG.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 self-start lg:self-auto">
          <div className="inline-flex items-center gap-1.5 rounded-md border border-[#DEDCD5] bg-[#F8F7F4] px-2.5 py-1.5 text-xs">
            <label htmlFor="relevance-top-k" className="font-medium text-[#6D747A]">
              Top-K:
            </label>
            <select
              id="relevance-top-k"
              value={topK}
              disabled={busy}
              onChange={(e) => setTopK(Number(e.target.value))}
              className="bg-transparent font-semibold text-[#202A33] focus:outline-none"
            >
              <option value={3}>3 chunks</option>
              <option value={5}>5 chunks</option>
              <option value={8}>8 chunks</option>
            </select>
          </div>

          <button
            type="button"
            onClick={() => setShowConfig((prev) => !prev)}
            className="inline-flex items-center gap-1.5 rounded-md border border-[#DEDCD5] bg-white px-3 py-1.5 text-xs font-semibold text-[#202A33] transition hover:border-[#226192]"
          >
            <SlidersHorizontal className="h-3.5 w-3.5 text-[#226192]" />
            {showConfig ? 'Hide Config' : `Weights & Questions (${parsedQuestions.length})`}
          </button>

          {data && (data.status === 'partial' || data.status === 'failed') && (
            <button
              type="button"
              disabled={busy || isLoading}
              onClick={() => void handleRetryFailed()}
              className="inline-flex items-center gap-1.5 rounded-md border border-[#EF8557] bg-[#EF8557]/10 px-3.5 py-1.5 text-xs font-semibold text-[#9c3e18] transition hover:bg-[#EF8557]/20 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {isRetryingFailed ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Retrying...
                </>
              ) : (
                <>
                  <RefreshCw className="h-3.5 w-3.5" />
                  Retry Failed Questions
                </>
              )}
            </button>
          )}

          <button
            type="button"
            disabled={busy || isLoading || parsedQuestions.length === 0}
            onClick={() => void handleRunEvaluation()}
            className="inline-flex items-center gap-2 rounded-md bg-[#226192] px-4 py-1.5 text-xs font-semibold text-white transition hover:bg-[#1a4c73] disabled:cursor-not-allowed disabled:opacity-60"
          >
            {isRunning ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                Evaluating 8 Methods...
              </>
            ) : (
              <>
                <Play className="h-3.5 w-3.5" />
                {data && data.status !== 'not_evaluated' ? 'Re-evaluate' : 'Evaluate Now'}
              </>
            )}
          </button>
        </div>
      </div>

      {/* Methodology & Non-Accuracy Notice */}
      <div className="flex items-start gap-2.5 rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] px-4 py-3 text-xs text-[#6D747A]">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-[#226192]" />
        <p className="leading-relaxed">
          <strong className="font-semibold text-[#202A33]">Retrieval Relevance Estimate (Not Chatbot Answer Accuracy):</strong>{' '}
          {data?.scoring_methodology_note ||
            'Context Relevance Score is estimated locally using batched all-MiniLM-L6-v2 embeddings, FAISS rank-aware DCG weighting, query term/bigram coverage, and corpus contrast, then combined with structural metrics (0–100). These metrics measure retrieval quality and chunk structure, not final Gemini answer correctness.'}
        </p>
      </div>

      {/* Collapsible Weights + Evaluation Question Set Editor */}
      {showConfig && (
        <div className="space-y-4 rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] p-4">
          <div className="grid grid-cols-1 gap-4 border-b border-[#DEDCD5] pb-3 sm:grid-cols-2">
            <div>
              <label
                htmlFor="rel-weight-slider"
                className="flex items-center justify-between text-xs font-semibold text-[#202A33]"
              >
                <span>Context Relevance Weight</span>
                <span className="text-[#226192]">{relevancePctWeight}%</span>
              </label>
              <input
                id="rel-weight-slider"
                type="range"
                min={0}
                max={100}
                step={5}
                value={relevancePctWeight}
                disabled={busy}
                onChange={(e) => handleRelevanceWeightChange(Number(e.target.value))}
                className="mt-1.5 w-full accent-[#226192]"
              />
            </div>
            <div>
              <div className="flex items-center justify-between text-xs font-semibold text-[#202A33]">
                <span>Structural Quality Weight</span>
                <span className="text-[#226192]">{structuralPctWeight}%</span>
              </div>
              <p className="mt-2 text-[11px] text-[#6D747A]">
                Automatically balanced to 100% total weight ({relevancePctWeight}% relevance + {structuralPctWeight}% structural).
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wide text-[#202A33]">
                Representative Evaluation Dataset ({parsedQuestions.length} questions)
              </h3>
              <p className="text-[11px] text-[#6D747A]">
                All eight chunking methods for {displayPdfName} are tested against this identical question list and Top-{topK} retrieval setting.
              </p>
            </div>
            <button
              type="button"
              onClick={handleResetDefaults}
              disabled={busy}
              className="inline-flex items-center gap-1 rounded border border-[#DEDCD5] bg-white px-2.5 py-1 text-[11px] font-medium text-[#202A33] hover:border-[#226192]"
            >
              <RotateCcw className="h-3 w-3" />
              Reset Defaults
            </button>
          </div>
          <textarea
            rows={5}
            value={questionsText}
            disabled={busy}
            onChange={(e) => setQuestionsText(e.target.value)}
            placeholder="Enter one representative evaluation question per line..."
            className="w-full rounded-md border border-[#DEDCD5] bg-white px-3 py-2 text-xs leading-relaxed text-[#202A33] focus:border-[#226192] focus:outline-none"
          />
        </div>
      )}

      {/* Stale Cache Notice */}
      {data && data.is_stale && data.status !== 'not_evaluated' && (
        <div className="flex items-start gap-2.5 rounded-lg border border-[#EF8557] bg-[#EF8557]/10 px-4 py-3 text-xs text-[#9c3e18]">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <div>
            <p className="font-semibold">Saved Results Are Outdated</p>
            <p className="mt-0.5 leading-relaxed">
              {data.stale_reason || 'Document data or evaluation weights/configuration changed since this cached run.'}{' '}
              Click <strong className="font-semibold">Re-evaluate</strong> to refresh scores and active RAG selection.
            </p>
          </div>
        </div>
      )}

      {/* Preserved Cache Warning on Failed Re-run */}
      {rerunNotice && (
        <div className="flex items-start gap-2.5 rounded-lg border border-[#EF8557] bg-[#EF8557]/10 px-4 py-3 text-xs text-[#9c3e18]">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <div>
            <p className="font-semibold">Re-evaluation Incomplete — Saved Results Preserved</p>
            <p className="mt-0.5 leading-relaxed">{rerunNotice}</p>
          </div>
        </div>
      )}

      {/* Request Error */}
      {requestError && (
        <div className="flex items-start gap-2.5 rounded-lg border border-rose-300 bg-rose-50 px-4 py-3 text-xs text-rose-900">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-700" />
          <div>
            <p className="font-semibold">Evaluation Request Failed</p>
            <p className="mt-0.5">{requestError}</p>
          </div>
        </div>
      )}

      {/* Partial / Failed Banner */}
      {data && (data.status === 'failed' || data.status === 'partial') && data.warning && (
        <div
          className={`flex items-start gap-2.5 rounded-lg border px-4 py-3 text-xs ${
            data.status === 'failed'
              ? 'border-rose-300 bg-rose-50 text-rose-900'
              : 'border-[#EF8557] bg-[#EF8557]/10 text-[#9c3e18]'
          }`}
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <div>
            <p className="font-semibold">
              {data.status === 'failed'
                ? 'Evaluation Failed'
                : 'Partial Evaluation — Comparative Ranking Withheld'}
            </p>
            <p className="mt-0.5 leading-relaxed">{data.warning}</p>
          </div>
        </div>
      )}

      {/* Main Content */}
      {isLoading ? (
        <div className="flex items-center justify-center gap-2 rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] py-12 text-sm text-[#6D747A]">
          <Loader2 className="h-4 w-4 animate-spin text-[#226192]" />
          <span>Loading persisted PDF evaluation results...</span>
        </div>
      ) : !data || data.status === 'not_evaluated' ? (
        <div className="rounded-lg border border-dashed border-[#DEDCD5] bg-[#F8F7F4] px-6 py-8 text-center">
          <Sparkles className="mx-auto h-6 w-6 text-[#226192]" />
          <h3 className="mt-2 font-display text-lg font-semibold text-[#202A33]">
            Ready to Evaluate & Select Best Method for {displayPdfName}
          </h3>
          <p className="mx-auto mt-1 max-w-xl text-xs leading-relaxed text-[#6D747A]">
            Click <strong className="text-[#202A33]">Evaluate Now</strong> to benchmark all eight chunking methods locally ({relevancePctWeight}% Context Relevance + {structuralPctWeight}% Structural Quality) across {parsedQuestions.length} representative questions and Top-{topK} retrieval. Results are saved permanently.
          </p>
        </div>
      ) : (
        <div className="space-y-6">
          {/* Summary KPI Strip */}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-4">
            <div className="rounded-lg border border-[#EF8557]/60 bg-[#EF8557]/10 p-4">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] font-semibold uppercase tracking-wide text-[#9c3e18]">
                  Selected Best Method
                </span>
                <Award className="h-4 w-4 text-[#EF8557]" />
              </div>
              <p className="mt-1.5 font-display text-lg font-semibold text-[#202A33]">
                {isComparisonComplete
                  ? data.best_selection_method_label ?? data.best_method_label ?? 'Unavailable'
                  : 'Pending Completion'}
              </p>
              <p className="mt-0.5 text-xs font-semibold text-[#9c3e18]">
                {isComparisonComplete && data.best_selection_score != null
                  ? `${data.best_selection_score.toFixed(1)}/100 PDF Selection Score`
                  : isComparisonComplete && data.best_relevance_score_pct !== null
                    ? `${data.best_relevance_score_pct.toFixed(1)} Relevance Score`
                    : 'Requires all 8 methods'}
              </p>
            </div>

            <div className="rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] p-4">
              <span className="text-[11px] font-semibold uppercase tracking-wide text-[#6D747A]">
                Selection Formula
              </span>
              <p className="mt-1.5 font-display text-lg font-semibold text-[#226192]">
                {effectiveRelPct}% / {effectiveStrPct}%
              </p>
              <p className="mt-0.5 text-[11px] text-[#6D747A]">
                Context Relevance + Structural Quality
              </p>
            </div>

            <div className="rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] p-4">
              <span className="text-[11px] font-semibold uppercase tracking-wide text-[#6D747A]">
                Average Context Relevance
              </span>
              <p className="mt-1.5 font-display text-2xl font-semibold text-[#226192]">
                {isComparisonComplete && data.overall_average_relevance_pct !== null
                  ? `${data.overall_average_relevance_pct.toFixed(1)}/100`
                  : 'Incomplete'}
              </p>
              <p className="mt-0.5 text-[11px] text-[#6D747A]">
                {data.completed_questions_count}/{data.total_method_questions_count} evaluations · {formatDurationMs(data.evaluation_duration_ms)}
              </p>
            </div>

            <div className="rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] p-4">
              <span className="text-[11px] font-semibold uppercase tracking-wide text-[#6D747A]">
                Benchmark Config
              </span>
              <p className="mt-1.5 font-display text-lg font-semibold text-[#202A33]">
                {data.questions.length} Questions · Top-{data.top_k}
              </p>
              <p className="mt-0.5 truncate text-[11px] capitalize text-[#6D747A]">
                Status: <strong className="text-[#202A33]">{data.status}</strong> · {data.evaluation_mode || 'fast_local'}
              </p>
            </div>
          </div>

          {/* Horizontal Bar Chart Comparing Weighted PDF Chunking Selection Score */}
          {isComparisonComplete && chartData.some((d) => d.hasValidScore) && (
            <div className="rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] p-5">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="text-sm font-semibold text-[#202A33]">
                    PDF Chunking Selection Score Across All 8 Methods ({displayPdfName})
                  </h3>
                  <p className="text-xs text-[#6D747A]">
                    Combined score ({effectiveRelPct}% Context Relevance + {effectiveStrPct}% Structural Quality) normalized on a 0–100 scale.
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-3 text-[11px] text-[#6D747A]">
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-2.5 w-2.5 rounded-sm bg-[#EF8557]" />
                    Selected for This PDF
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-2.5 w-2.5 rounded-sm bg-[#226192]" />
                    Candidate Methods
                  </span>
                </div>
              </div>

              <div className="h-72 w-full min-w-0">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={chartData}
                    layout="vertical"
                    margin={{ top: 4, right: 24, left: 16, bottom: 4 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="#DEDCD5" horizontal={false} />
                    <XAxis
                      type="number"
                      domain={[0, 100]}
                      tick={{ fontSize: 11, fill: '#6D747A' }}
                      stroke="#DEDCD5"
                    />
                    <YAxis
                      type="category"
                      dataKey="label"
                      width={132}
                      tick={{ fontSize: 11, fill: '#202A33', fontWeight: 500 }}
                      stroke="#DEDCD5"
                    />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#FFFFFF',
                        borderColor: '#DEDCD5',
                        borderRadius: '8px',
                        fontSize: '12px',
                        color: '#202A33',
                      }}
                      formatter={(value, _name, item) => {
                        const payload = item?.payload as (typeof chartData)[number] | undefined
                        if (!payload?.hasValidScore) {
                          return ['Incomplete', 'PDF Selection Score']
                        }
                        return [
                          `${Number(value).toFixed(1)}/100 (Rel ${payload.relevanceScore.toFixed(1)} · Str ${payload.structuralScore.toFixed(1)})`,
                          payload.fullLabel,
                        ]
                      }}
                    />
                    <Bar dataKey="selectionScore" radius={[0, 4, 4, 0]} barSize={20}>
                      {chartData.map((entry) => (
                        <Cell
                          key={entry.method}
                          fill={
                            !entry.hasValidScore
                              ? '#DEDCD5'
                              : entry.isBest
                                ? '#EF8557'
                                : '#226192'
                          }
                        />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}

          {/* Eight-Method Comparison Matrix Table */}
          <div className="space-y-2">
            <h3 className="text-sm font-semibold text-[#202A33]">
              Eight-Method Comparison Matrix ({displayPdfName})
            </h3>
            <div className="overflow-x-auto rounded-lg border border-[#DEDCD5]">
              <table className="min-w-full divide-y divide-[#DEDCD5] text-left text-xs">
                <thead className="bg-[#F8F7F4] text-[11px] font-semibold uppercase tracking-wide text-[#6D747A]">
                  <tr>
                    <th className="px-3 py-3">Rank</th>
                    <th className="px-3 py-3">Chunking Method</th>
                    <th className="px-3 py-3 text-right">Chunks</th>
                    <th className="px-3 py-3 text-right">Avg Size</th>
                    <th className="px-3 py-3 text-right">Context Relevance</th>
                    <th className="px-3 py-3 text-right">Structural Score</th>
                    <th className="px-3 py-3 text-right">PDF Selection Score</th>
                    <th className="px-3 py-3">Status</th>
                    <th className="px-3 py-3 text-right">Breakdown</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#DEDCD5] bg-white">
                  {sortedMethods.map((method, idx) => {
                    const isBest =
                      isComparisonComplete && method.method_name === activeWinnerMethod
                    const isExpanded = selectedMethodDetail?.method_name === method.method_name

                    return (
                      <tr
                        key={method.method_name}
                        className={`transition hover:bg-[#F8F7F4]/80 ${
                          isExpanded
                            ? 'bg-[#226192]/[0.06]'
                            : isBest
                              ? 'bg-[#EF8557]/[0.06]'
                              : ''
                        }`}
                      >
                        <td className="px-3 py-3 font-semibold text-[#6D747A]">
                          #{method.selection_rank ?? idx + 1}
                        </td>
                        <td className="px-3 py-3 font-medium text-[#202A33]">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span>{method.method_label}</span>
                            {isBest && (
                              <span className="inline-flex items-center gap-1 rounded-full bg-[#EF8557] px-2 py-0.5 text-[10px] font-semibold text-white">
                                <Award className="h-3 w-3" />
                                Selected Best
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="px-3 py-3 text-right tabular-nums text-[#202A33]">
                          {method.total_chunks}
                        </td>
                        <td className="px-3 py-3 text-right tabular-nums text-[#6D747A]">
                          {Math.round(method.average_chunk_size)} chars
                        </td>
                        <td className="px-3 py-3 text-right tabular-nums">
                          {method.context_relevance_score_pct !== null ? (
                            <span className="font-semibold text-[#226192]">
                              {method.context_relevance_score_pct.toFixed(1)}/100
                            </span>
                          ) : (
                            <span className="font-medium text-[#9c3e18]">
                              {method.status === 'partial' ? 'Withheld' : 'Failed'}
                            </span>
                          )}
                        </td>
                        <td className="px-3 py-3 text-right tabular-nums text-[#202A33]">
                          {method.overall_quality_score.toFixed(1)}/100
                        </td>
                        <td className="px-3 py-3 text-right tabular-nums">
                          {method.weighted_selection_score != null ? (
                            <span
                              className={`font-bold ${
                                isBest ? 'text-[#9c3e18]' : 'text-[#202A33]'
                              }`}
                            >
                              {method.weighted_selection_score.toFixed(1)}/100
                            </span>
                          ) : (
                            <span className="text-[#6D747A]">—</span>
                          )}
                        </td>
                        <td className="px-3 py-3">
                          {method.status === 'evaluated' && (
                            <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-800">
                              <CheckCircle2 className="h-3 w-3" />
                              {method.valid_questions_count}/{method.total_questions_count}
                            </span>
                          )}
                          {method.status === 'partial' && (
                            <span className="inline-flex items-center gap-1 rounded-full border border-[#EF8557]/50 bg-[#EF8557]/10 px-2 py-0.5 text-[11px] font-medium text-[#9c3e18]">
                              <AlertTriangle className="h-3 w-3" />
                              Partial ({method.valid_questions_count}/{method.total_questions_count})
                            </span>
                          )}
                          {method.status === 'failed' && (
                            <span className="inline-flex items-center gap-1 rounded-full border border-rose-200 bg-rose-50 px-2 py-0.5 text-[11px] font-medium text-rose-800">
                              <AlertCircle className="h-3 w-3" />
                              0/{method.total_questions_count}
                            </span>
                          )}
                        </td>
                        <td className="px-3 py-3 text-right">
                          <div className="inline-flex items-center gap-1.5">
                            <button
                              type="button"
                              aria-expanded={isExpanded}
                              onClick={() => handleToggleMethodDetails(method.method_name)}
                              className={`inline-flex items-center gap-1 rounded border px-2.5 py-1 text-[11px] font-medium transition ${
                                isExpanded
                                  ? 'border-[#226192] bg-[#226192] text-white'
                                  : 'border-[#DEDCD5] bg-white text-[#202A33] hover:border-[#226192]'
                              }`}
                            >
                              {isExpanded ? (
                                <ChevronDown className="h-3 w-3" />
                              ) : (
                                <ChevronRight className="h-3 w-3" />
                              )}
                              {isExpanded ? 'Hide' : 'Details'}
                            </button>
                            {onSelectInspectMethod && (
                              <button
                                type="button"
                                onClick={() => onSelectInspectMethod(method.method_name)}
                                className="whitespace-nowrap rounded border border-[#DEDCD5] bg-[#F8F7F4] px-2.5 py-1 text-[11px] font-medium text-[#226192] hover:border-[#226192]"
                              >
                                Inspect Chunks
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {/* Per-Question, Top-3 Chunk & 7 Structural Metrics Breakdown */}
          {selectedMethodDetail && (
            <div
              ref={detailPanelRef}
              className="space-y-4 rounded-lg border border-[#226192]/40 bg-[#F8F7F4] p-5"
            >
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#DEDCD5] pb-3">
                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-wide text-[#226192]">
                    Question-Level & Seven Structural Criteria Snapshot
                  </p>
                  <h3 className="font-display text-lg font-semibold text-[#202A33]">
                    {selectedMethodDetail.method_label}
                  </h3>
                </div>
                <div className="flex items-center gap-3">
                  <div className="text-xs font-semibold text-[#202A33]">
                    {selectedMethodDetail.weighted_selection_score != null
                      ? `PDF Selection Score: ${selectedMethodDetail.weighted_selection_score.toFixed(1)}/100 (Rel ${selectedMethodDetail.context_relevance_score_pct?.toFixed(1)} · Str ${selectedMethodDetail.overall_quality_score.toFixed(1)})`
                      : `Completed ${selectedMethodDetail.valid_questions_count}/${selectedMethodDetail.total_questions_count} questions`}
                  </div>
                  <button
                    type="button"
                    aria-label="Close breakdown details"
                    onClick={() => setExpandedMethod(null)}
                    className="inline-flex items-center gap-1 rounded border border-[#DEDCD5] bg-white px-2 py-1 text-[11px] font-medium text-[#6D747A] hover:border-[#226192] hover:text-[#202A33]"
                  >
                    <X className="h-3 w-3" />
                    Close
                  </button>
                </div>
              </div>

              {selectedMethodDetail.structural_criterion_scores &&
                Object.keys(selectedMethodDetail.structural_criterion_scores).length > 0 && (
                  <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-7">
                    {Object.entries(selectedMethodDetail.structural_criterion_scores).map(
                      ([key, crit]) => (
                        <div
                          key={key}
                          className="rounded border border-[#DEDCD5] bg-white px-2.5 py-2 text-[11px]"
                        >
                          <p className="truncate font-medium text-[#6D747A]" title={crit.label}>
                            {crit.label}
                          </p>
                          <p className="mt-0.5 font-semibold text-[#202A33]">
                            {crit.score !== null ? `${crit.score.toFixed(1)}/100` : 'N/A'}
                          </p>
                        </div>
                      ),
                    )}
                  </div>
                )}

              {selectedMethodDetail.error_message && (
                <div className="rounded border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
                  {selectedMethodDetail.error_message}
                </div>
              )}

              <div className="max-h-[540px] space-y-3 overflow-y-auto pr-1">
                {selectedMethodDetail.question_results.map((qr, qIdx) => (
                  <div
                    key={`${selectedMethodDetail.method_name}-q-${qIdx}`}
                    className="space-y-2.5 rounded-lg border border-[#DEDCD5] bg-white p-4"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <p className="text-xs font-semibold text-[#202A33] sm:text-sm">
                        Q{qIdx + 1}. {qr.question}
                      </p>
                      <span
                        className={`shrink-0 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
                          qr.status === 'evaluated'
                            ? 'border-[#226192]/30 bg-[#226192]/10 text-[#226192]'
                            : qr.status === 'no_chunks'
                              ? 'border-[#DEDCD5] bg-[#F8F7F4] text-[#6D747A]'
                              : 'border-rose-200 bg-rose-50 text-rose-800'
                        }`}
                      >
                        {qr.status === 'evaluated' && qr.relevance_score_pct !== null
                          ? `Relevance ${qr.relevance_score_pct.toFixed(1)}/100`
                          : qr.status === 'no_chunks'
                            ? 'No chunks retrieved'
                            : 'Failed'}
                      </span>
                    </div>

                    {qr.error_message && (
                      <p className="text-xs text-rose-700">{qr.error_message}</p>
                    )}

                    {qr.chunk_ratings.length > 0 && (
                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                        {qr.chunk_ratings.map((cr) => {
                          const displayScore =
                            cr.chunk_relevance_score ??
                            (cr.relevance_rating !== null ? cr.relevance_rating * 20 : null)
                          return (
                            <div
                              key={`${cr.chunk_id}-${cr.rank}`}
                              className="rounded border border-[#DEDCD5] bg-[#F8F7F4] p-2.5 text-[11px]"
                            >
                              <div className="flex items-center justify-between gap-2">
                                <span className="font-semibold text-[#202A33]">
                                  Rank #{cr.rank} · Page {cr.page}
                                </span>
                                <span
                                  className={`rounded border px-1.5 py-0.5 font-semibold ${scoreBadgeClass(displayScore)}`}
                                >
                                  {displayScore !== null ? `Est. ${displayScore.toFixed(1)}` : 'N/A'}
                                </span>
                              </div>
                              <p className="mt-1 text-[10px] font-medium text-[#226192]">
                                Raw cosine similarity: {cr.similarity_score.toFixed(3)}
                              </p>
                              {cr.chunk_preview && (
                                <p className="mt-1 line-clamp-2 text-[10px] italic text-[#6D747A]">
                                  “{cr.chunk_preview}”
                                </p>
                              )}
                              {cr.rationale && (
                                <p className="mt-1 leading-relaxed text-[#202A33]">{cr.rationale}</p>
                              )}
                            </div>
                          )
                        })}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  )
}
