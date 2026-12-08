import React, { useEffect, useMemo, useState } from 'react'
import {
  AlertCircle,
  Award,
  CheckCircle2,
  Loader2,
  RefreshCw,
  SlidersHorizontal,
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
import type {
  ChunkMethodName,
  ChunkingSelectionStatusResponse,
  DocumentChunkingEvaluationResponse,
  MethodEvaluationResult,
} from '../../types/document'

interface ChunkingQualityAnalyticsProps {
  evaluation: DocumentChunkingEvaluationResponse | null
  activeSelection: ChunkingSelectionStatusResponse | null
  isLoading: boolean
  error: string | null
  onRetryEvaluation: () => void
  onOpenChunkingStudio: () => void
}

function getMethodBarColor(
  methodName: ChunkMethodName,
  recommendedMethod: ChunkMethodName | null,
  activeMethod: ChunkMethodName | null,
): string {
  if (methodName === recommendedMethod) return '#EF8557'
  if (methodName === activeMethod) return '#226192'
  return '#8CA9C4'
}

export const ChunkingQualityAnalytics: React.FC<ChunkingQualityAnalyticsProps> = ({
  evaluation,
  activeSelection,
  isLoading,
  error,
  onRetryEvaluation,
  onOpenChunkingStudio,
}) => {
  const recommendedMethod = evaluation?.recommendation.recommended_method ?? null
  const activeMethod = activeSelection?.has_selection ? activeSelection.selected_method : null

  const sortedMethods = useMemo<MethodEvaluationResult[]>(() => {
    if (!evaluation) return []
    return [...evaluation.methods].sort(
      (a, b) => b.overall_quality_score - a.overall_quality_score,
    )
  }, [evaluation])

  const [inspectedMethodName, setInspectedMethodName] = useState<ChunkMethodName | null>(null)

  useEffect(() => {
    if (!sortedMethods.length) {
      setInspectedMethodName(null)
      return
    }
    if (
      inspectedMethodName &&
      sortedMethods.some((m) => m.method_name === inspectedMethodName)
    ) {
      return
    }
    const defaultTarget =
      activeMethod && sortedMethods.some((m) => m.method_name === activeMethod)
        ? activeMethod
        : recommendedMethod && sortedMethods.some((m) => m.method_name === recommendedMethod)
          ? recommendedMethod
          : sortedMethods[0].method_name
    setInspectedMethodName(defaultTarget)
  }, [sortedMethods, activeMethod, recommendedMethod, inspectedMethodName])

  const inspectedMethod = useMemo(
    () => sortedMethods.find((m) => m.method_name === inspectedMethodName) ?? sortedMethods[0] ?? null,
    [sortedMethods, inspectedMethodName],
  )

  const chartData = useMemo(
    () =>
      sortedMethods.map((m) => ({
        method_name: m.method_name,
        label: m.method_label,
        score: Number(m.overall_quality_score.toFixed(1)),
        chunks: m.total_chunks,
        coverage: Number((m.content_coverage * 100).toFixed(1)),
        isRecommended: m.method_name === recommendedMethod,
        isActive: m.method_name === activeMethod,
      })),
    [sortedMethods, recommendedMethod, activeMethod],
  )

  const criteriaList = useMemo(() => {
    if (!inspectedMethod) return []
    return Object.values(inspectedMethod.individual_criterion_scores)
  }, [inspectedMethod])

  return (
    <section
      aria-label="Chunking Quality Analytics"
      className="min-w-0 rounded-xl border border-[#DEDCD5] bg-white p-5 sm:p-6"
    >
      <div className="flex flex-col gap-3 border-b border-[#DEDCD5] pb-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#226192]">
            Eight-Method Evaluation
          </p>
          <h2 className="mt-1 font-display text-2xl font-semibold text-[#202A33]">
            Chunking Quality Analytics
          </h2>
          <p className="mt-1 text-xs text-[#6D747A]">
            Quality scores, criterion breakdown, and leading-method margin reported directly by the chunking evaluator.
          </p>
        </div>

        <button
          type="button"
          onClick={onOpenChunkingStudio}
          className="inline-flex shrink-0 items-center gap-1.5 self-start rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] px-3.5 py-2 text-xs font-semibold text-[#226192] transition-colors hover:border-[#226192] hover:bg-white"
        >
          <SlidersHorizontal className="h-3.5 w-3.5" />
          <span>Manage in Chunking Studio</span>
        </button>
      </div>

      {isLoading ? (
        <div className="flex items-center justify-center gap-2 py-12 text-sm text-[#6D747A]">
          <Loader2 className="h-5 w-5 animate-spin text-[#226192]" />
          <span>Loading chunking evaluation analytics...</span>
        </div>
      ) : error ? (
        <div className="mt-5 rounded-lg border border-[#F1BFA9] bg-[#FFF8F5] p-4 text-sm text-[#8F3D1E]">
          <div className="flex items-start gap-2.5">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#EF8557]" />
            <div className="min-w-0 flex-1 space-y-2">
              <p className="font-semibold">Unable to load chunking evaluation</p>
              <p className="text-xs text-[#7A3B23]">{error}</p>
              <div className="flex flex-wrap gap-2 pt-1">
                <button
                  type="button"
                  onClick={onRetryEvaluation}
                  className="inline-flex items-center gap-1.5 rounded-md border border-[#EF8557] bg-white px-3 py-1.5 text-xs font-semibold text-[#C5542B] hover:bg-[#FFF0E8]"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                  <span>Retry</span>
                </button>
                <button
                  type="button"
                  onClick={onOpenChunkingStudio}
                  className="inline-flex items-center gap-1.5 rounded-md border border-[#DEDCD5] bg-white px-3 py-1.5 text-xs font-semibold text-[#202A33] hover:border-[#226192]"
                >
                  <span>Open Chunking Studio</span>
                </button>
              </div>
            </div>
          </div>
        </div>
      ) : !evaluation ? (
        <div className="mt-5 rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] p-6 text-center">
          <p className="text-sm font-medium text-[#202A33]">
            Chunking evaluation metrics are not yet available for this document.
          </p>
          <p className="mt-1 text-xs text-[#6D747A]">
            Open Chunking Studio to generate all eight chunking outputs and compute document-specific quality scores.
          </p>
          <button
            type="button"
            onClick={onOpenChunkingStudio}
            className="mt-4 inline-flex items-center gap-1.5 rounded-lg bg-[#226192] px-4 py-2 text-xs font-semibold text-white hover:bg-[#1B4E75]"
          >
            Open Chunking Studio
          </button>
        </div>
      ) : (
        <div className="mt-5 space-y-6">
          {/* Status Summary Cards: Recommended vs Active vs Leading Margin */}
          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            <div className="rounded-lg border border-[#F2C9B6] bg-[#FFF9F6] p-4">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] font-semibold uppercase tracking-wide text-[#B5532A]">
                  Recommended Method
                </span>
                <Award className="h-4 w-4 text-[#EF8557]" />
              </div>
              <p className="mt-2 font-display text-lg font-semibold text-[#202A33]">
                {evaluation.recommendation.recommended_method_label ?? 'Insufficient Evidence'}
              </p>
              <p className="mt-1 text-xs text-[#6D747A]">
                {evaluation.recommendation.recommended_score !== null
                  ? `Score: ${evaluation.recommendation.recommended_score.toFixed(1)} / 100`
                  : 'No numeric winner'}
              </p>
            </div>

            <div className="rounded-lg border border-[#C6DCEB] bg-[#F4F8FB] p-4">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] font-semibold uppercase tracking-wide text-[#226192]">
                  Active RAG Method
                </span>
                <CheckCircle2 className="h-4 w-4 text-[#226192]" />
              </div>
              <p className="mt-2 font-display text-lg font-semibold text-[#202A33]">
                {activeSelection?.selected_method_label ?? 'Not Selected'}
              </p>
              <p className="mt-1 text-xs text-[#6D747A]">
                {activeSelection?.has_selection
                  ? `${activeSelection.selection_type === 'manual' ? 'Manual selection' : 'Recommended selection'} · ${activeSelection.active_index_vector_count} vectors`
                  : 'Select an active method in Chunking Studio'}
              </p>
            </div>

            <div className="rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] p-4">
              <span className="text-[11px] font-semibold uppercase tracking-wide text-[#6D747A]">
                Lead Margin (#1 vs #2)
              </span>
              <p className="mt-2 font-display text-lg font-semibold text-[#202A33]">
                {evaluation.recommendation.score_margin.toFixed(2)} pts
              </p>
              <p className="mt-1 text-xs text-[#6D747A]">
                {evaluation.recommendation.runner_up_method_label
                  ? `Runner-up: ${evaluation.recommendation.runner_up_method_label} (${evaluation.recommendation.runner_up_score?.toFixed(1) ?? '—'})`
                  : 'Runner-up unavailable'}
                {evaluation.recommendation.close_tie_detected ? ' · Close tie' : ''}
              </p>
            </div>
          </div>

          {/* Rationale Strip */}
          {evaluation.recommendation.reason && (
            <div className="rounded-lg border border-[#DEDCD5] bg-[#FAF9F6] px-4 py-3 text-xs leading-relaxed text-[#202A33]">
              <span className="font-semibold text-[#226192]">Recommendation Rationale: </span>
              {evaluation.recommendation.reason}
            </div>
          )}

          {/* Horizontal Bar Comparison Chart + Compact Table */}
          <div className="grid min-w-0 grid-cols-1 gap-6 lg:grid-cols-12">
            <div className="min-w-0 lg:col-span-7">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-[#202A33]">
                  Overall Quality Score Comparison (0–100)
                </h3>
                <div className="flex flex-wrap items-center gap-3 text-[11px] text-[#6D747A]">
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-2.5 w-2.5 rounded-sm bg-[#EF8557]" />
                    Recommended
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-2.5 w-2.5 rounded-sm bg-[#226192]" />
                    Active RAG
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-2.5 w-2.5 rounded-sm bg-[#8CA9C4]" />
                    Candidate
                  </span>
                </div>
              </div>

              <div className="min-w-0 w-full rounded-lg border border-[#DEDCD5] bg-[#FAF9F6] p-3">
                <div className="h-[310px] w-full min-w-0">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      data={chartData}
                      layout="vertical"
                      margin={{ top: 6, right: 20, left: 6, bottom: 6 }}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke="#E5E2DA" horizontal={false} />
                      <XAxis
                        type="number"
                        domain={[0, 100]}
                        tick={{ fontSize: 11, fill: '#6D747A' }}
                        stroke="#DEDCD5"
                      />
                      <YAxis
                        type="category"
                        dataKey="label"
                        width={138}
                        tick={{ fontSize: 11, fill: '#202A33' }}
                        stroke="#DEDCD5"
                      />
                      <Tooltip
                        cursor={{ fill: '#EAE6DE', opacity: 0.4 }}
                        contentStyle={{
                          backgroundColor: '#FFFFFF',
                          borderColor: '#DEDCD5',
                          borderRadius: '8px',
                          fontSize: '12px',
                          color: '#202A33',
                        }}
                        formatter={(value: number) => [`${value.toFixed(1)} / 100`, 'Quality Score']}
                      />
                      <Bar dataKey="score" radius={[0, 5, 5, 0]} barSize={20}>
                        {chartData.map((entry) => (
                          <Cell
                            key={entry.method_name}
                            fill={getMethodBarColor(
                              entry.method_name,
                              recommendedMethod,
                              activeMethod,
                            )}
                          />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </div>

            {/* Compact Score Breakdown */}
            <div className="min-w-0 lg:col-span-5">
              <h3 className="mb-3 text-sm font-semibold text-[#202A33]">
                Method Metrics Summary
              </h3>
              <div className="overflow-x-auto rounded-lg border border-[#DEDCD5]">
                <table className="w-full border-collapse text-left text-xs">
                  <thead className="bg-[#F8F7F4] text-[11px] uppercase tracking-wide text-[#6D747A]">
                    <tr className="border-b border-[#DEDCD5]">
                      <th className="px-3 py-2 font-semibold">Method</th>
                      <th className="px-2.5 py-2 text-right font-semibold">Score</th>
                      <th className="px-2.5 py-2 text-right font-semibold">Chunks</th>
                      <th className="px-2.5 py-2 text-right font-semibold">Cov.</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#EAE7DF] bg-white">
                    {sortedMethods.map((m) => {
                      const isRec = m.method_name === recommendedMethod
                      const isAct = m.method_name === activeMethod
                      const isSelectedRow = m.method_name === inspectedMethod?.method_name
                      return (
                        <tr
                          key={m.method_name}
                          onClick={() => setInspectedMethodName(m.method_name)}
                          className={`cursor-pointer transition-colors ${
                            isSelectedRow ? 'bg-[#F4F8FB]' : 'hover:bg-[#FAF9F6]'
                          }`}
                        >
                          <td className="px-3 py-2 font-medium text-[#202A33]">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span>{m.method_label}</span>
                              {isRec && (
                                <span className="rounded bg-[#FFF0E8] px-1.5 py-0.5 text-[10px] font-semibold text-[#B5532A]">
                                  Rec
                                </span>
                              )}
                              {isAct && (
                                <span className="rounded bg-[#EEF5FA] px-1.5 py-0.5 text-[10px] font-semibold text-[#226192]">
                                  Active
                                </span>
                              )}
                            </div>
                          </td>
                          <td className="px-2.5 py-2 text-right font-semibold text-[#202A33]">
                            {m.overall_quality_score.toFixed(1)}
                          </td>
                          <td className="px-2.5 py-2 text-right text-[#6D747A]">
                            {m.total_chunks}
                          </td>
                          <td className="px-2.5 py-2 text-right text-[#6D747A]">
                            {(m.content_coverage * 100).toFixed(0)}%
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
              <p className="mt-2 text-[11px] text-[#6D747A]">
                Click any method row to inspect its criterion-level breakdown below.
              </p>
            </div>
          </div>

          {/* Individual Evaluation Criteria Inspector */}
          {inspectedMethod && (
            <div className="rounded-lg border border-[#DEDCD5] bg-[#FAF9F6] p-4 sm:p-5">
              <div className="flex flex-col gap-2 border-b border-[#DEDCD5] pb-3 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <h3 className="text-sm font-semibold text-[#202A33]">
                    Criterion Breakdown: {inspectedMethod.method_label}
                  </h3>
                  <p className="text-xs text-[#6D747A]">
                    Avg size {Math.round(inspectedMethod.average_chunk_size)} chars (range{' '}
                    {inspectedMethod.minimum_chunk_size}–{inspectedMethod.maximum_chunk_size}) ·{' '}
                    Duplication {(inspectedMethod.duplication_rate * 100).toFixed(1)}%
                  </p>
                </div>

                <select
                  aria-label="Inspect chunking method criteria"
                  value={inspectedMethod.method_name}
                  onChange={(e) => setInspectedMethodName(e.target.value as ChunkMethodName)}
                  className="max-w-full rounded-md border border-[#DEDCD5] bg-white px-2.5 py-1.5 text-xs font-medium text-[#202A33] focus:border-[#226192] focus:outline-none"
                >
                  {sortedMethods.map((m) => (
                    <option key={m.method_name} value={m.method_name}>
                      {m.method_label} ({m.overall_quality_score.toFixed(1)})
                    </option>
                  ))}
                </select>
              </div>

              <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {criteriaList.map((crit) => {
                  const pct =
                    crit.available && crit.score !== null
                      ? Math.max(0, Math.min(100, crit.score))
                      : 0
                  return (
                    <div
                      key={crit.name}
                      className="rounded-lg border border-[#DEDCD5] bg-white p-3.5 space-y-2"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <span className="text-xs font-semibold text-[#202A33]">{crit.label}</span>
                        <span className="shrink-0 rounded bg-[#F8F7F4] px-1.5 py-0.5 text-[10px] font-medium text-[#6D747A]">
                          w={Math.round(crit.effective_weight * 100)}%
                        </span>
                      </div>

                      <div className="flex items-baseline justify-between text-xs">
                        <span className="font-semibold text-[#226192]">
                          {crit.available && crit.score !== null
                            ? `${crit.score.toFixed(1)} / 100`
                            : 'N/A (unavailable)'}
                        </span>
                        <span className="text-[11px] capitalize text-[#6D747A]">
                          {crit.metric_type}
                        </span>
                      </div>

                      <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#EAE6DE]">
                        <div
                          className={`h-full rounded-full ${
                            crit.available ? 'bg-[#226192]' : 'bg-[#DEDCD5]'
                          }`}
                          style={{ width: `${pct}%` }}
                        />
                      </div>

                      <p className="text-[11px] leading-snug text-[#6D747A]">{crit.details}</p>
                    </div>
                  )
                })}
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  )
}
