import { useEffect, useMemo, useState } from 'react'
import {
  AlertCircle,
  AlertTriangle,
  Award,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Info,
  Loader2,
  Play,
  RotateCcw,
  Sparkles,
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

interface RelevanceEvaluationSectionProps {
  documentId: string | null
  documentName?: string | null
  onSelectInspectMethod?: (method: ChunkMethodName) => void
}

function ratingBadgeClass(rating: number | null): string {
  if (rating === null) return 'border-[#DEDCD5] bg-[#F8F7F4] text-[#6D747A]'
  if (rating >= 4) return 'border-emerald-200 bg-emerald-50 text-emerald-800'
  if (rating >= 3) return 'border-[#226192]/30 bg-[#226192]/10 text-[#226192]'
  if (rating >= 2) return 'border-[#EF8557]/40 bg-[#EF8557]/10 text-[#9c3e18]'
  return 'border-rose-200 bg-rose-50 text-rose-800'
}

export function RelevanceEvaluationSection({
  documentId,
  documentName,
  onSelectInspectMethod,
}: RelevanceEvaluationSectionProps) {
  const [data, setData] = useState<DocumentRelevanceEvaluationResponse | null>(null)
  const [defaultQuestions, setDefaultQuestions] = useState<string[]>([])
  const [questionsText, setQuestionsText] = useState<string>('')
  const [topK, setTopK] = useState<number>(3)
  const [isLoading, setIsLoading] = useState<boolean>(false)
  const [isRunning, setIsRunning] = useState<boolean>(false)
  const [requestError, setRequestError] = useState<string | null>(null)
  const [expandedMethod, setExpandedMethod] = useState<ChunkMethodName | null>(null)
  const [showConfig, setShowConfig] = useState<boolean>(false)

  useEffect(() => {
    if (!documentId) {
      setData(null)
      setDefaultQuestions([])
      setQuestionsText('')
      setRequestError(null)
      setExpandedMethod(null)
      return
    }

    let cancelled = false
    setIsLoading(true)
    setRequestError(null)
    setExpandedMethod(null)

    getChunkingRelevanceEvaluation(documentId)
      .then((res) => {
        if (cancelled) return
        setData(res)
        setDefaultQuestions(res.questions)
        setQuestionsText(res.questions.join('\n'))
        setTopK(res.top_k || 3)
        if (res.best_method_by_relevance) {
          setExpandedMethod(res.best_method_by_relevance)
        }
      })
      .catch((err) => {
        if (cancelled) return
        setRequestError(
          err instanceof Error
            ? err.message
            : 'Unable to load context relevance evaluation status.',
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

  const handleRunEvaluation = async () => {
    if (!documentId) return
    if (parsedQuestions.length === 0) {
      setRequestError('Please enter at least one evaluation question before running.')
      return
    }

    setIsRunning(true)
    setRequestError(null)
    try {
      const res = await runChunkingRelevanceEvaluation(documentId, {
        questions: parsedQuestions,
        top_k: topK,
        refresh: true,
      })
      setData(res)
      if (res.best_method_by_relevance) {
        setExpandedMethod(res.best_method_by_relevance)
      }
    } catch (err) {
      setRequestError(
        err instanceof Error
          ? err.message
          : 'Failed to run context relevance evaluation.',
      )
    } finally {
      setIsRunning(false)
    }
  }

  const handleResetDefaults = () => {
    if (defaultQuestions.length > 0) {
      setQuestionsText(defaultQuestions.join('\n'))
    }
    setTopK(3)
    setRequestError(null)
  }

  const sortedMethods = useMemo<MethodRelevanceResult[]>(() => {
    if (!data?.methods?.length) return []
    return [...data.methods].sort((a, b) => {
      const aScore = a.context_relevance_score_pct ?? -1
      const bScore = b.context_relevance_score_pct ?? -1
      if (bScore !== aScore) return bScore - aScore
      return b.overall_quality_score - a.overall_quality_score
    })
  }, [data])

  const chartData = useMemo(
    () =>
      sortedMethods.map((m) => ({
        method: m.method_name,
        label: m.method_label.replace(' Chunking', ''),
        fullLabel: m.method_label,
        relevanceScore: m.context_relevance_score_pct ?? 0,
        hasValidScore: m.context_relevance_score_pct !== null,
        sumRatings: m.sum_ratings,
        maxRatings: m.max_possible_ratings,
        qualityScore: m.overall_quality_score,
        isBest: m.method_name === data?.best_method_by_relevance,
      })),
    [sortedMethods, data?.best_method_by_relevance],
  )

  const selectedMethodDetail = useMemo(
    () => sortedMethods.find((m) => m.method_name === expandedMethod) ?? sortedMethods[0] ?? null,
    [sortedMethods, expandedMethod],
  )

  if (!documentId) {
    return null
  }

  return (
    <section
      aria-label="Context Relevance Score Evaluation Matrix"
      className="space-y-6 rounded-lg border border-[#DEDCD5] bg-white p-6"
    >
      {/* Header */}
      <div className="flex flex-col gap-4 border-b border-[#DEDCD5] pb-4 lg:flex-row lg:items-start lg:justify-between">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#226192]">
            Retrieval Quality Benchmark
          </p>
          <h2 className="mt-1 font-display text-2xl font-semibold text-[#202A33]">
            Context Relevance Score (%) Matrix
          </h2>
          <p className="mt-1 max-w-3xl text-xs leading-relaxed text-[#6D747A] sm:text-sm">
            Evaluates how effectively each of the eight chunking strategies retrieves relevant context for representative document questions using blind 0–5 grading across the same queries and Top-K depth.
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
              disabled={isRunning}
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
            {showConfig ? 'Hide Questions' : `Questions (${parsedQuestions.length})`}
          </button>

          <button
            type="button"
            disabled={isRunning || isLoading || parsedQuestions.length === 0}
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
                {data && data.status !== 'not_evaluated' ? 'Re-run Relevance Eval' : 'Evaluate Relevance'}
              </>
            )}
          </button>
        </div>
      </div>

      {/* Scope Distinction Notice */}
      <div className="flex items-start gap-2.5 rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] px-4 py-3 text-xs text-[#6D747A]">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-[#226192]" />
        <p className="leading-relaxed">
          <strong className="font-semibold text-[#202A33]">Retrieval Context Relevance vs. Chatbot Answer Accuracy:</strong>{' '}
          Context Relevance Score measures only whether retrieved Top-K chunks contain pertinent facts (scored 0–5 blindly without exposing chunking method names: <span className="font-medium text-[#202A33]">(Sum of Ratings / Max Possible Ratings) × 100</span>). It does not evaluate final LLM answer fluency or completeness.
        </p>
      </div>

      {/* Collapsible Evaluation Question Set Editor */}
      {showConfig && (
        <div className="space-y-3 rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wide text-[#202A33]">
                Representative Evaluation Dataset ({parsedQuestions.length} questions)
              </h3>
              <p className="text-[11px] text-[#6D747A]">
                All eight chunking methods are tested against this exact question list and Top-{topK} retrieval setting. One question per line.
              </p>
            </div>
            <button
              type="button"
              onClick={handleResetDefaults}
              disabled={isRunning}
              className="inline-flex items-center gap-1 rounded border border-[#DEDCD5] bg-white px-2.5 py-1 text-[11px] font-medium text-[#202A33] hover:border-[#226192]"
            >
              <RotateCcw className="h-3 w-3" />
              Reset Defaults
            </button>
          </div>
          <textarea
            rows={4}
            value={questionsText}
            disabled={isRunning}
            onChange={(e) => setQuestionsText(e.target.value)}
            placeholder="Enter one representative evaluation question per line..."
            className="w-full rounded-md border border-[#DEDCD5] bg-white px-3 py-2 text-xs text-[#202A33] focus:border-[#226192] focus:outline-none"
          />
        </div>
      )}

      {/* Error / Warning States */}
      {requestError && (
        <div className="flex items-start gap-2.5 rounded-lg border border-rose-300 bg-rose-50 px-4 py-3 text-xs text-rose-900">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-700" />
          <div>
            <p className="font-semibold">Evaluation Request Failed</p>
            <p className="mt-0.5">{requestError}</p>
          </div>
        </div>
      )}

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
                ? 'Context Relevance Evaluation Could Not Complete'
                : 'Partial Relevance Evaluation Completed'}
            </p>
            <p className="mt-0.5 leading-relaxed">{data.warning}</p>
          </div>
        </div>
      )}

      {/* Loading / Not Yet Evaluated */}
      {isLoading ? (
        <div className="flex items-center justify-center gap-2 rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] py-12 text-sm text-[#6D747A]">
          <Loader2 className="h-4 w-4 animate-spin text-[#226192]" />
          <span>Checking saved context relevance evaluation...</span>
        </div>
      ) : !data || data.status === 'not_evaluated' ? (
        <div className="rounded-lg border border-dashed border-[#DEDCD5] bg-[#F8F7F4] px-6 py-8 text-center">
          <Sparkles className="mx-auto h-6 w-6 text-[#226192]" />
          <h3 className="mt-2 font-display text-lg font-semibold text-[#202A33]">
            Ready to Benchmark Retrieval Relevance
          </h3>
          <p className="mx-auto mt-1 max-w-xl text-xs leading-relaxed text-[#6D747A]">
            Click <strong className="text-[#202A33]">Evaluate Relevance</strong> above to score Top-{topK} retrieved passages across all eight chunking methods for{' '}
            <span className="font-medium text-[#202A33]">{documentName || data?.document_name || 'this document'}</span>{' '}
            using {parsedQuestions.length} representative question(s).
          </p>
        </div>
      ) : (
        <div className="space-y-6">
          {/* Summary KPI Strip */}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            <div className="rounded-lg border border-[#EF8557]/60 bg-[#EF8557]/10 p-4">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] font-semibold uppercase tracking-wide text-[#9c3e18]">
                  Highest Context Relevance
                </span>
                <Award className="h-4 w-4 text-[#EF8557]" />
              </div>
              <p className="mt-1.5 font-display text-lg font-semibold text-[#202A33]">
                {data.best_method_label ?? 'Unavailable'}
              </p>
              <p className="mt-0.5 text-xs font-semibold text-[#9c3e18]">
                {data.best_relevance_score_pct !== null
                  ? `${data.best_relevance_score_pct.toFixed(1)}% Context Relevance`
                  : 'Evaluation failed'}
              </p>
            </div>

            <div className="rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] p-4">
              <span className="text-[11px] font-semibold uppercase tracking-wide text-[#6D747A]">
                Overall Average Relevance
              </span>
              <p className="mt-1.5 font-display text-2xl font-semibold text-[#226192]">
                {data.overall_average_relevance_pct !== null
                  ? `${data.overall_average_relevance_pct.toFixed(1)}%`
                  : 'N/A'}
              </p>
              <p className="mt-0.5 text-[11px] text-[#6D747A]">
                Mean across valid evaluated methods
              </p>
            </div>

            <div className="rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] p-4">
              <span className="text-[11px] font-semibold uppercase tracking-wide text-[#6D747A]">
                Evaluation Configuration
              </span>
              <p className="mt-1.5 font-display text-lg font-semibold text-[#202A33]">
                {data.questions.length} Questions · Top-{data.top_k}
              </p>
              <p className="mt-0.5 text-[11px] text-[#6D747A]">
                Identical query set & blind 0–5 scale
              </p>
            </div>
          </div>

          {/* Bar Chart Comparing Context Relevance Score (%) Across All 8 Methods */}
          {chartData.some((d) => d.hasValidScore) && (
            <div className="rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] p-5">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="text-sm font-semibold text-[#202A33]">
                    Context Relevance Score Comparison Across All 8 Chunking Methods
                  </h3>
                  <p className="text-xs text-[#6D747A]">
                    Higher percentage indicates retrieved chunks contain more directly relevant information for the evaluation queries.
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-3 text-[11px] text-[#6D747A]">
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-2.5 w-2.5 rounded-sm bg-[#EF8557]" />
                    Highest Relevance
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-2.5 w-2.5 rounded-sm bg-[#226192]" />
                    Other Methods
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
                      tickFormatter={(v) => `${v}%`}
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
                          return ['Evaluation failed', 'Context Relevance']
                        }
                        return [
                          `${Number(value).toFixed(1)}% (${payload.sumRatings ?? 0}/${payload.maxRatings} pts)`,
                          payload.fullLabel,
                        ]
                      }}
                    />
                    <Bar dataKey="relevanceScore" radius={[0, 4, 4, 0]} barSize={20}>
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

          {/* Updated Comparison Matrix Table */}
          <div className="space-y-2">
            <h3 className="text-sm font-semibold text-[#202A33]">
              Eight-Method Evaluation Matrix
            </h3>
            <div className="overflow-x-auto rounded-lg border border-[#DEDCD5]">
              <table className="min-w-full divide-y divide-[#DEDCD5] text-left text-xs">
                <thead className="bg-[#F8F7F4] text-[11px] font-semibold uppercase tracking-wide text-[#6D747A]">
                  <tr>
                    <th className="px-4 py-3">Chunking Method</th>
                    <th className="px-4 py-3 text-right">Chunks</th>
                    <th className="px-4 py-3 text-right">Avg Chunk Size</th>
                    <th className="px-4 py-3 text-right">Context Relevance (%)</th>
                    <th className="px-4 py-3 text-right">Structural Quality</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3 text-right">Details</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#DEDCD5] bg-white">
                  {sortedMethods.map((method) => {
                    const isBest = method.method_name === data.best_method_by_relevance
                    const isExpanded = selectedMethodDetail?.method_name === method.method_name

                    return (
                      <tr
                        key={method.method_name}
                        className={`transition hover:bg-[#F8F7F4]/80 ${
                          isBest ? 'bg-[#EF8557]/[0.06]' : ''
                        }`}
                      >
                        <td className="px-4 py-3 font-medium text-[#202A33]">
                          <div className="flex flex-wrap items-center gap-2">
                            <span>{method.method_label}</span>
                            {isBest && (
                              <span className="inline-flex items-center gap-1 rounded-full bg-[#EF8557] px-2 py-0.5 text-[10px] font-semibold text-white">
                                <Award className="h-3 w-3" />
                                Highest Relevance
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="px-4 py-3 text-right tabular-nums text-[#202A33]">
                          {method.total_chunks}
                        </td>
                        <td className="px-4 py-3 text-right tabular-nums text-[#6D747A]">
                          {Math.round(method.average_chunk_size)} chars
                        </td>
                        <td className="px-4 py-3 text-right">
                          {method.context_relevance_score_pct !== null ? (
                            <div className="inline-flex flex-col items-end">
                              <span
                                className={`font-semibold tabular-nums ${
                                  isBest ? 'text-[#9c3e18]' : 'text-[#226192]'
                                }`}
                              >
                                {method.context_relevance_score_pct.toFixed(1)}%
                              </span>
                              <span className="text-[10px] text-[#6D747A]">
                                {method.sum_ratings ?? 0}/{method.max_possible_ratings} pts
                              </span>
                            </div>
                          ) : (
                            <span className="font-medium text-rose-700">Failed</span>
                          )}
                        </td>
                        <td className="px-4 py-3 text-right tabular-nums text-[#202A33]">
                          {method.overall_quality_score.toFixed(1)}/100
                        </td>
                        <td className="px-4 py-3">
                          {method.status === 'evaluated' && (
                            <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-800">
                              <CheckCircle2 className="h-3 w-3" />
                              Evaluated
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
                              Failed
                            </span>
                          )}
                        </td>
                        <td className="px-4 py-3 text-right">
                          <div className="inline-flex items-center gap-2">
                            <button
                              type="button"
                              onClick={() =>
                                setExpandedMethod((curr) =>
                                  curr === method.method_name ? null : method.method_name,
                                )
                              }
                              className="inline-flex items-center gap-1 rounded border border-[#DEDCD5] bg-white px-2.5 py-1 text-[11px] font-medium text-[#202A33] hover:border-[#226192]"
                            >
                              {isExpanded ? (
                                <ChevronDown className="h-3 w-3" />
                              ) : (
                                <ChevronRight className="h-3 w-3" />
                              )}
                              Questions
                            </button>
                            {onSelectInspectMethod && (
                              <button
                                type="button"
                                onClick={() => onSelectInspectMethod(method.method_name)}
                                className="rounded border border-[#DEDCD5] bg-[#F8F7F4] px-2.5 py-1 text-[11px] font-medium text-[#226192] hover:border-[#226192]"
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

          {/* Per-Question and Per-Chunk Breakdown */}
          {selectedMethodDetail && (
            <div className="space-y-4 rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] p-5">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#DEDCD5] pb-3">
                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-wide text-[#226192]">
                    Question-Level Breakdown
                  </p>
                  <h3 className="font-display text-lg font-semibold text-[#202A33]">
                    {selectedMethodDetail.method_label}
                  </h3>
                </div>
                <div className="text-xs font-semibold text-[#202A33]">
                  {selectedMethodDetail.context_relevance_score_pct !== null
                    ? `Relevance: ${selectedMethodDetail.context_relevance_score_pct.toFixed(1)}% (${selectedMethodDetail.sum_ratings ?? 0}/${selectedMethodDetail.max_possible_ratings})`
                    : 'Relevance evaluation failed'}
                </div>
              </div>

              {selectedMethodDetail.error_message && (
                <div className="rounded border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
                  {selectedMethodDetail.error_message}
                </div>
              )}

              <div className="space-y-3">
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
                          ? `${qr.relevance_score_pct.toFixed(1)}% (${qr.sum_ratings}/${qr.max_possible_ratings})`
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
                        {qr.chunk_ratings.map((cr) => (
                          <div
                            key={`${cr.chunk_id}-${cr.rank}`}
                            className="rounded border border-[#DEDCD5] bg-[#F8F7F4] p-2.5 text-[11px]"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-semibold text-[#202A33]">
                                Rank #{cr.rank} · Page {cr.page}
                              </span>
                              <span
                                className={`rounded border px-1.5 py-0.5 font-semibold ${ratingBadgeClass(cr.relevance_rating)}`}
                              >
                                {cr.relevance_rating !== null ? `${cr.relevance_rating}/5` : 'N/A'}
                              </span>
                            </div>
                            <p className="mt-1 text-[10px] text-[#6D747A]">
                              Vector similarity: {(cr.similarity_score * 100).toFixed(1)}%
                            </p>
                            {cr.rationale && (
                              <p className="mt-1 leading-relaxed text-[#202A33]">{cr.rationale}</p>
                            )}
                          </div>
                        ))}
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
