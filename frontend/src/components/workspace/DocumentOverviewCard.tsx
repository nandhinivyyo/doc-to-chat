import React from 'react'
import {
  AlertTriangle,
  Calendar,
  CheckCircle2,
  FileText,
  HardDrive,
  Image as ImageIcon,
  Layers,
  Loader2,
  ScanText,
  Table2,
} from 'lucide-react'
import type {
  ChunkingSelectionStatusResponse,
  ClassifiedDocumentResponse,
  DocumentExtractionResponse,
} from '../../types/document'

interface DocumentOverviewCardProps {
  extraction: DocumentExtractionResponse
  classification: ClassifiedDocumentResponse | null
  activeSelection: ChunkingSelectionStatusResponse | null
  isUploading: boolean
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function formatDate(iso?: string): string | null {
  if (!iso) return null
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return null
  return d.toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  })
}

export const DocumentOverviewCard: React.FC<DocumentOverviewCardProps> = ({
  extraction,
  classification,
  activeSelection,
  isUploading,
}) => {
  const { summary } = extraction
  const isWarning = summary.status === 'completed_with_warnings'
  const uploadDate = formatDate(summary.created_at)

  const stages: { label: string; state: 'done' | 'active' | 'pending' }[] = isUploading
    ? [
        { label: 'Uploaded', state: 'done' },
        { label: 'Extracting', state: 'active' },
        { label: 'Classifying', state: 'active' },
        { label: 'Chunking', state: 'pending' },
        { label: 'Ready', state: 'pending' },
      ]
    : [
        { label: 'Uploaded', state: 'done' },
        { label: 'Extracting', state: 'done' },
        { label: 'Classifying', state: classification ? 'done' : 'pending' },
        {
          label: 'Chunking',
          state: activeSelection?.has_selection ? 'done' : 'done',
        },
        { label: 'Ready', state: 'done' },
      ]

  return (
    <div className="rounded-lg border border-[#DEDCD5] bg-white p-6 space-y-6">
      {/* Header Row */}
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-[#DEDCD5] pb-5">
        <div className="flex min-w-0 items-start gap-3.5">
          <span className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-md border border-[#DEDCD5] bg-[#F8F7F4] text-[#226192]">
            <FileText className="h-5 w-5" />
          </span>
          <div className="min-w-0">
            <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#226192]">
              Selected Document Overview
            </p>
            <h2 className="mt-0.5 truncate font-display text-xl font-semibold text-[#202A33]">
              {summary.document}
            </h2>
            <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-[#6D747A]">
              <span className="inline-flex items-center gap-1">
                <Layers className="h-3.5 w-3.5 text-[#226192]" />
                {summary.total_pages} {summary.total_pages === 1 ? 'page' : 'pages'}
              </span>
              <span className="inline-flex items-center gap-1">
                <HardDrive className="h-3.5 w-3.5 text-[#6D747A]" />
                {formatBytes(summary.file_size_bytes)}
              </span>
              {uploadDate && (
                <span className="inline-flex items-center gap-1">
                  <Calendar className="h-3.5 w-3.5 text-[#6D747A]" />
                  Uploaded {uploadDate}
                </span>
              )}
            </div>
          </div>
        </div>

        <span
          className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 text-xs font-semibold ${
            isWarning
              ? 'bg-[#EF8557]/15 text-[#b5532a]'
              : 'bg-[#226192]/10 text-[#226192]'
          }`}
        >
          {isWarning ? (
            <AlertTriangle className="h-3.5 w-3.5" />
          ) : (
            <CheckCircle2 className="h-3.5 w-3.5" />
          )}
          {isWarning ? 'Ready with Warnings' : 'Ready'}
        </span>
      </div>

      {/* Extraction Summary */}
      <div>
        <h3 className="text-xs font-semibold uppercase tracking-[0.14em] text-[#6D747A]">
          Extraction Summary
        </h3>
        <dl className="mt-3 grid grid-cols-2 gap-x-6 gap-y-3 rounded-md border border-[#DEDCD5] bg-[#F8F7F4] p-4 sm:grid-cols-3 lg:grid-cols-5">
          <div>
            <dt className="flex items-center gap-1.5 text-xs text-[#6D747A]">
              <Layers className="h-3.5 w-3.5 text-[#226192]" />
              Total Pages
            </dt>
            <dd className="mt-1 text-lg font-semibold text-[#202A33]">{summary.total_pages}</dd>
          </div>

          <div>
            <dt className="flex items-center gap-1.5 text-xs text-[#6D747A]">
              <FileText className="h-3.5 w-3.5 text-[#226192]" />
              Text Items
            </dt>
            <dd className="mt-1 text-lg font-semibold text-[#202A33]">
              {summary.text_items}
              {classification && (
                <span className="ml-1 text-xs font-normal text-[#6D747A]">
                  ({classification.stats.clean_text_items} clean)
                </span>
              )}
            </dd>
          </div>

          <div>
            <dt className="flex items-center gap-1.5 text-xs text-[#6D747A]">
              <Table2 className="h-3.5 w-3.5 text-[#226192]" />
              Tables Detected
            </dt>
            <dd className="mt-1 text-lg font-semibold text-[#202A33]">{summary.tables}</dd>
          </div>

          <div>
            <dt className="flex items-center gap-1.5 text-xs text-[#6D747A]">
              <ImageIcon className="h-3.5 w-3.5 text-[#EF8557]" />
              Images Detected
            </dt>
            <dd className="mt-1 text-lg font-semibold text-[#202A33]">
              {summary.images}
              {classification && (
                <span className="ml-1 text-xs font-normal text-[#6D747A]">
                  ({classification.stats.content_images} figures)
                </span>
              )}
            </dd>
          </div>

          <div className="col-span-2 sm:col-span-1">
            <dt className="flex items-center gap-1.5 text-xs text-[#6D747A]">
              <ScanText className="h-3.5 w-3.5 text-[#6D747A]" />
              OCR Status
            </dt>
            <dd className="mt-1 text-sm font-semibold text-[#202A33]">
              {summary.ocr_used ? `Applied (${summary.ocr_pages.length}p)` : 'Not Required'}
            </dd>
          </div>
        </dl>
      </div>

      {/* Document Processing Pipeline Status (Truthful State) */}
      <div>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-[0.14em] text-[#6D747A]">
            Processing Status
          </h3>
          {activeSelection?.has_selection && activeSelection.selected_method_label && (
            <span className="text-xs font-medium text-[#226192]">
              Active Strategy: {activeSelection.selected_method_label}
            </span>
          )}
        </div>

        <ol className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-5">
          {stages.map((st) => (
            <li
              key={st.label}
              className={`flex items-center gap-2 rounded-md border px-3 py-2 text-xs font-medium ${
                st.state === 'active'
                  ? 'border-[#EF8557] bg-[#EF8557]/10 text-[#202A33]'
                  : st.state === 'done'
                    ? 'border-[#DEDCD5] bg-[#F8F7F4] text-[#202A33]'
                    : 'border-[#DEDCD5] bg-white text-[#6D747A]'
              }`}
            >
              {st.state === 'active' ? (
                <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-[#EF8557]" />
              ) : (
                <CheckCircle2
                  className={`h-3.5 w-3.5 shrink-0 ${
                    st.state === 'done' ? 'text-[#226192]' : 'text-[#DEDCD5]'
                  }`}
                />
              )}
              <span>{st.label}</span>
            </li>
          ))}
        </ol>
      </div>

      {summary.errors.length > 0 && (
        <div className="rounded-md border border-[#EF8557]/40 bg-[#EF8557]/10 p-3.5 text-xs text-[#9c3e18]">
          <p className="font-semibold">Processing Notes</p>
          <ul className="mt-1 list-disc space-y-0.5 pl-4">
            {summary.errors.map((err, idx) => (
              <li key={idx}>{err}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}
