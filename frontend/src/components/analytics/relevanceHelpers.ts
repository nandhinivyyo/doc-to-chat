import type {
  DocumentRelevanceEvaluationResponse,
  MethodRelevanceResult,
} from '../../types/document'

export function sortMethodsForComparison(
  methods: MethodRelevanceResult[],
  allowSelectionRanking: boolean,
): MethodRelevanceResult[] {
  return [...methods].sort((a, b) => {
    if (allowSelectionRanking) {
      const aWeighted = a.weighted_selection_score ?? a.context_relevance_score_pct ?? -1
      const bWeighted = b.weighted_selection_score ?? b.context_relevance_score_pct ?? -1
      if (bWeighted !== aWeighted) return bWeighted - aWeighted
    }
    return b.overall_quality_score - a.overall_quality_score
  })
}

export function formatEvaluatedTimestamp(iso: string | null): string {
  if (!iso) return 'Not yet evaluated'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return date.toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function formatDurationMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined || Number.isNaN(ms)) return '—'
  if (ms < 1000) return `${Math.round(ms)} ms`
  return `${(ms / 1000).toFixed(2)} s`
}

export function resolveRerunState(
  previous: DocumentRelevanceEvaluationResponse | null,
  incoming: DocumentRelevanceEvaluationResponse,
): {
  nextData: DocumentRelevanceEvaluationResponse
  preservedWarning: string | null
} {
  const prevWasCompleted = previous !== null && previous.status === 'completed'
  if (prevWasCompleted && incoming.status !== 'completed') {
    return {
      nextData: previous,
      preservedWarning:
        incoming.warning ||
        'Re-run did not complete across all 8 methods; previously saved complete evaluation results remain displayed.',
    }
  }
  return {
    nextData: incoming,
    preservedWarning: null,
  }
}

export function describeCacheBadge(
  data: DocumentRelevanceEvaluationResponse,
): {
  label: string
  tone: 'cached' | 'fresh' | 'stale' | 'none'
} {
  if (data.status === 'not_evaluated' || data.cache_source === 'none') {
    return { label: 'Not Evaluated', tone: 'none' }
  }
  if (data.is_stale) {
    return { label: 'Cached · Outdated', tone: 'stale' }
  }
  if (data.cache_source === 'newly_evaluated') {
    return { label: 'Newly Evaluated & Saved', tone: 'fresh' }
  }
  return { label: 'Cached Result', tone: 'cached' }
}
