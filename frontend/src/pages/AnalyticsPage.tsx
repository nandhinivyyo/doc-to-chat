import React, { useEffect, useState } from 'react'
import { BarChart3, FileUp, Loader2 } from 'lucide-react'
import { ChunkingQualityAnalytics } from '../components/analytics/ChunkingQualityAnalytics'
import { OverviewMetricsStrip } from '../components/analytics/OverviewMetricsStrip'
import { RelevanceEvaluationSection } from '../components/analytics/RelevanceEvaluationSection'
import { getChunkingEvaluation } from '../services/api'
import type {
  ChunkingSelectionStatusResponse,
  DocumentChunkingEvaluationResponse,
  DocumentExtractionResponse,
  DocumentSummary,
} from '../types/document'

interface AnalyticsPageProps {
  documents: DocumentSummary[]
  extraction: DocumentExtractionResponse | null
  activeSelection: ChunkingSelectionStatusResponse | null
  isLoadingDocument?: boolean
  onSelectDocument: (documentId: string) => void
  onOpenChunkingStudio: () => void
  onUploadDocument: () => void
}

export const AnalyticsPage: React.FC<AnalyticsPageProps> = ({
  documents,
  extraction,
  activeSelection,
  isLoadingDocument = false,
  onSelectDocument,
  onOpenChunkingStudio,
  onUploadDocument,
}) => {
  const [evaluation, setEvaluation] = useState<DocumentChunkingEvaluationResponse | null>(null)
  const [evalError, setEvalError] = useState<string | null>(null)
  const [loadingEval, setLoadingEval] = useState(false)
  const [retryCounter, setRetryCounter] = useState(0)

  const docId = extraction?.summary.document_id ?? null

  useEffect(() => {
    if (!docId) {
      setEvaluation(null)
      setEvalError(null)
      return
    }

    let cancelled = false
    setEvaluation(null)
    setEvalError(null)
    setLoadingEval(true)

    void getChunkingEvaluation(docId)
      .then((res) => {
        if (!cancelled) {
          setEvaluation(res)
          setEvalError(null)
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          const message =
            err instanceof Error ? err.message : 'Failed to load chunking evaluation.'
          setEvaluation(null)
          setEvalError(message)
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingEval(false)
      })

    return () => {
      cancelled = true
    }
  }, [docId, retryCounter])

  if (documents.length === 0 && !extraction) {
    return (
      <div className="rounded-xl border border-[#DEDCD5] bg-[#F8F7F4] p-12 text-center">
        <BarChart3 className="mx-auto h-8 w-8 text-[#226192]" />
        <h1 className="mt-4 font-display text-2xl font-semibold text-[#202A33]">
          Document Analytics
        </h1>
        <p className="mt-2 text-sm text-[#6D747A]">
          Upload your first PDF document to explore corpus overview metrics and chunking evaluation scores.
        </p>
        <button
          type="button"
          onClick={onUploadDocument}
          className="mt-5 inline-flex items-center gap-2 rounded-lg bg-[#226192] px-4 py-2 text-sm font-semibold text-white hover:bg-[#1B4E75]"
        >
          <FileUp className="h-4 w-4" />
          <span>Upload Document</span>
        </button>
      </div>
    )
  }

  return (
    <div className="min-w-0 space-y-7">
      {/* Editorial Dashboard Header */}
      <header className="flex flex-col gap-4 border-b border-[#DEDCD5] pb-5 lg:flex-row lg:items-end lg:justify-between">
        <div className="min-w-0">
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#226192]">
            Intelligence Telemetry
          </p>
          <h1 className="mt-1 font-display text-3xl font-semibold text-[#202A33]">
            Document Analytics
          </h1>
          <p className="mt-1 text-sm text-[#6D747A]">
            Explore document processing insights and chunking quality evaluation.
          </p>
        </div>

        {/* Document Selector */}
        {documents.length > 0 && (
          <div className="flex min-w-0 flex-col gap-1.5 sm:flex-row sm:items-center">
            <label
              htmlFor="analytics-document-selector"
              className="shrink-0 text-xs font-semibold text-[#202A33]"
            >
              Active Document:
            </label>
            <select
              id="analytics-document-selector"
              aria-label="Select document for analytics"
              value={docId ?? ''}
              onChange={(e) => {
                if (e.target.value) onSelectDocument(e.target.value)
              }}
              className="min-w-0 w-full max-w-full rounded-lg border border-[#DEDCD5] bg-white px-3 py-2 text-xs font-medium text-[#202A33] shadow-sm focus:border-[#226192] focus:outline-none sm:w-72"
            >
              {!docId && <option value="">Select a document...</option>}
              {documents.map((doc) => (
                <option key={doc.document_id} value={doc.document_id}>
                  {doc.document} ({doc.total_pages}p)
                </option>
              ))}
            </select>
          </div>
        )}
      </header>

      {/* All-Documents Corpus Overview (Only genuine API summary aggregates) */}
      <OverviewMetricsStrip documents={documents} />

      {/* Document-Specific Telemetry */}
      {isLoadingDocument ? (
        <div className="flex items-center justify-center gap-2 rounded-xl border border-[#DEDCD5] bg-white py-14 text-sm text-[#6D747A]">
          <Loader2 className="h-5 w-5 animate-spin text-[#226192]" />
          <span>Loading selected document analytics...</span>
        </div>
      ) : !extraction ? (
        <div className="rounded-xl border border-[#DEDCD5] bg-[#F8F7F4] p-8 text-center">
          <p className="font-display text-xl font-semibold text-[#202A33]">
            Select a Document Above
          </p>
          <p className="mt-1.5 text-sm text-[#6D747A]">
            Choose an uploaded PDF from the document selector to inspect its eight-method chunking quality analytics.
          </p>
        </div>
      ) : (
        <div className="min-w-0 space-y-7">
          {/* Chunking Quality Analytics */}
          <ChunkingQualityAnalytics
            evaluation={evaluation}
            activeSelection={activeSelection}
            isLoading={loadingEval}
            error={evalError}
            onRetryEvaluation={() => setRetryCounter((n) => n + 1)}
            onOpenChunkingStudio={onOpenChunkingStudio}
          />

          {/* Context Relevance Score (%) Evaluation Matrix */}
          <RelevanceEvaluationSection
            documentId={extraction.summary.document_id}
            documentName={extraction.summary.document}
            onSelectInspectMethod={() => onOpenChunkingStudio()}
          />
        </div>
      )}
    </div>
  )
}
