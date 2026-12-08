import React, { useRef, useState } from 'react'
import { ChevronDown, ChevronUp, Loader2, RefreshCw } from 'lucide-react'
import { ClassificationPreview } from '../components/ClassificationPreview'
import { ExtractionPreview } from '../components/ExtractionPreview'
import { FileUpload } from '../components/FileUpload'
import { DocumentOverviewCard } from '../components/workspace/DocumentOverviewCard'
import { DocumentQuickActions } from '../components/workspace/DocumentQuickActions'
import { WorkspaceEmptyState } from '../components/workspace/WorkspaceEmptyState'
import type {
  ChunkingSelectionStatusResponse,
  ClassifiedDocumentResponse,
  DocumentExtractionResponse,
  DocumentSummary,
} from '../types/document'
import type { WorkspaceTabTarget } from '../types/navigation'

interface IngestionPageProps {
  documents: DocumentSummary[]
  activeExtraction: DocumentExtractionResponse | null
  activeClassification: ClassifiedDocumentResponse | null
  activeSelection: ChunkingSelectionStatusResponse | null
  viewMode: WorkspaceTabTarget
  onViewModeChange: (mode: WorkspaceTabTarget) => void
  onSelectDocument: (documentId: string) => void
  onUpload: (files: File[]) => Promise<void>
  onReclassify: () => Promise<void>
  onExploreChunks: () => void
  onCompareMethods: () => void
  onOpenSemanticSearch: () => void
  onChatWithDocument: () => void
  isUploading: boolean
  isLoadingExtraction: boolean
  isClassifying: boolean
  uploadStatus: string | null
  error: string | null
  uploadSectionRef?: React.RefObject<HTMLDivElement>
}

export const IngestionPage: React.FC<IngestionPageProps> = ({
  documents,
  activeExtraction,
  activeClassification,
  activeSelection,
  viewMode,
  onViewModeChange,
  onSelectDocument,
  onUpload,
  onReclassify,
  onExploreChunks,
  onCompareMethods,
  onOpenSemanticSearch,
  onChatWithDocument,
  isUploading,
  isLoadingExtraction,
  isClassifying,
  uploadStatus,
  error,
  uploadSectionRef,
}) => {
  const [showContentInspector, setShowContentInspector] = useState(
    viewMode === 'classified' || viewMode === 'raw',
  )
  const inspectorRef = useRef<HTMLDivElement | null>(null)

  const handleFocusUpload = () => {
    uploadSectionRef?.current?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }

  const handleViewTablesAndImages = () => {
    onViewModeChange('classified')
    setShowContentInspector(true)
    window.setTimeout(() => {
      inspectorRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }, 60)
  }

  const summary = activeExtraction?.summary

  return (
    <div className="space-y-8">
      {/* A. Workspace Header */}
      <header className="flex flex-col gap-4 border-b border-[#DEDCD5] pb-6 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#226192]">
            Workspace
          </p>
          <h1 className="mt-1 font-display text-3xl font-semibold text-[#202A33] sm:text-4xl">
            Your Document Workspace
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-[#6D747A] sm:text-base">
            Upload, organize and explore your documents with intelligent AI-powered analysis.
          </p>
        </div>

        {documents.length > 0 && (
          <div className="flex flex-wrap items-center gap-2.5">
            {summary && (
              <span className="inline-flex items-center gap-1.5 rounded border border-[#DEDCD5] bg-white px-3 py-1.5 text-xs font-medium text-[#202A33]">
                <span
                  className={`h-2 w-2 rounded-full ${
                    summary.status === 'completed_with_warnings'
                      ? 'bg-[#EF8557]'
                      : 'bg-[#226192]'
                  }`}
                  aria-hidden="true"
                />
                {summary.status === 'completed_with_warnings' ? 'Ready (Warnings)' : 'Ready'}
              </span>
            )}

            <select
              value={summary?.document_id ?? ''}
              onChange={(e) => {
                if (e.target.value) onSelectDocument(e.target.value)
              }}
              aria-label="Select document in workspace"
              className="max-w-xs rounded-md border border-[#DEDCD5] bg-white px-3 py-2 text-xs font-semibold text-[#202A33] focus:border-[#226192] focus:outline-none"
            >
              {documents.map((doc) => (
                <option key={doc.document_id} value={doc.document_id}>
                  {doc.document} ({doc.total_pages}p)
                </option>
              ))}
            </select>
          </div>
        )}
      </header>

      {/* B + C + D: Spacious Two-Column Workspace */}
      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-12">
        <div ref={uploadSectionRef} className="lg:col-span-5">
          <FileUpload
            onUpload={onUpload}
            isUploading={isUploading}
            uploadStatus={uploadStatus}
            error={error}
          />
        </div>

        <div className="space-y-6 lg:col-span-7">
          {isLoadingExtraction ? (
            <div className="flex items-center justify-center gap-2.5 rounded-lg border border-[#DEDCD5] bg-white py-16 text-sm text-[#6D747A]">
              <Loader2 className="h-5 w-5 animate-spin text-[#226192]" />
              <span>Loading document extraction summary...</span>
            </div>
          ) : activeExtraction ? (
            <>
              <DocumentOverviewCard
                extraction={activeExtraction}
                classification={activeClassification}
                activeSelection={activeSelection}
                isUploading={isUploading}
              />

              <DocumentQuickActions
                onExploreChunks={onExploreChunks}
                onCompareMethods={onCompareMethods}
                onOpenSemanticSearch={onOpenSemanticSearch}
                onChatWithDocument={onChatWithDocument}
                onViewTablesAndImages={handleViewTablesAndImages}
              />
            </>
          ) : (
            <WorkspaceEmptyState onFocusUpload={handleFocusUpload} />
          )}
        </div>
      </div>

      {/* Collapsible Content Inspector (Classification & Raw Extraction) */}
      {!isLoadingExtraction && activeExtraction && (
        <section
          ref={inspectorRef}
          id="workspace-inspector"
          aria-label="Document Content Inspector"
          className="rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] p-5"
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="font-display text-lg font-semibold text-[#202A33]">
                Extracted Content Inspector
              </h2>
              <p className="text-xs text-[#6D747A]">
                Inspect cleaned prose, structured tables, figures, and raw page extraction items.
              </p>
            </div>

            <button
              type="button"
              onClick={() => setShowContentInspector((prev) => !prev)}
              className="inline-flex items-center gap-1.5 rounded-md border border-[#DEDCD5] bg-white px-3.5 py-2 text-xs font-semibold text-[#202A33] hover:border-[#226192]"
            >
              {showContentInspector ? (
                <>
                  Hide Content Inspector
                  <ChevronUp className="h-3.5 w-3.5" />
                </>
              ) : (
                <>
                  Show Extracted Tables, Images &amp; Text
                  <ChevronDown className="h-3.5 w-3.5" />
                </>
              )}
            </button>
          </div>

          {showContentInspector && (
            <div className="mt-5 space-y-4 border-t border-[#DEDCD5] pt-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => onViewModeChange('classified')}
                    className={`rounded-md px-3.5 py-1.5 text-xs font-semibold transition ${
                      viewMode !== 'raw'
                        ? 'bg-[#226192] text-white'
                        : 'border border-[#DEDCD5] bg-white text-[#202A33] hover:bg-[#EAE6DE]'
                    }`}
                  >
                    Classified Content &amp; Tables/Images
                  </button>
                  <button
                    type="button"
                    onClick={() => onViewModeChange('raw')}
                    className={`rounded-md px-3.5 py-1.5 text-xs font-semibold transition ${
                      viewMode === 'raw'
                        ? 'bg-[#226192] text-white'
                        : 'border border-[#DEDCD5] bg-white text-[#202A33] hover:bg-[#EAE6DE]'
                    }`}
                  >
                    Raw Extraction Preview
                  </button>
                </div>

                {viewMode !== 'raw' && (
                  <button
                    type="button"
                    disabled={isClassifying}
                    onClick={() => void onReclassify()}
                    className="inline-flex items-center gap-1.5 rounded-md border border-[#DEDCD5] bg-white px-3 py-1.5 text-xs font-semibold text-[#202A33] hover:border-[#226192] disabled:opacity-50"
                  >
                    <RefreshCw className={`h-3.5 w-3.5 ${isClassifying ? 'animate-spin' : ''}`} />
                    {isClassifying ? 'Classifying...' : 'Re-run Classification'}
                  </button>
                )}
              </div>

              {viewMode === 'raw' ? (
                <ExtractionPreview extraction={activeExtraction} />
              ) : activeClassification ? (
                <ClassificationPreview classified={activeClassification} />
              ) : null}
            </div>
          )}
        </section>
      )}
    </div>
  )
}
