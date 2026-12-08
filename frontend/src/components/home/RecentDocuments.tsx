import React from 'react'
import { ArrowRight, Calendar, FileText, FileUp, Layers } from 'lucide-react'
import type { DocumentSummary } from '../../types/document'

interface RecentDocumentsProps {
  documents: DocumentSummary[]
  onOpenDocument: (documentId: string) => void
  onUploadPdf: () => void
  onViewAllDocuments?: () => void
}

function formatDate(iso?: string): string | null {
  if (!iso) return null
  const parsed = new Date(iso)
  if (Number.isNaN(parsed.getTime())) return null
  return parsed.toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  })
}

export const RecentDocuments: React.FC<RecentDocumentsProps> = ({
  documents,
  onOpenDocument,
  onUploadPdf,
  onViewAllDocuments,
}) => {
  const recent = documents.slice(0, 6)

  return (
    <section aria-label="Recent Documents" className="space-y-6">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#226192]">
            Library
          </p>
          <h2 className="mt-1 font-display text-2xl font-semibold text-[#202A33] sm:text-3xl">
            Recent Documents
          </h2>
        </div>

        {documents.length > 0 && onViewAllDocuments && (
          <button
            type="button"
            onClick={onViewAllDocuments}
            className="inline-flex items-center gap-1.5 self-start text-sm font-semibold text-[#226192] transition hover:text-[#EF8557] sm:self-auto"
          >
            View all documents ({documents.length})
            <ArrowRight className="h-4 w-4" />
          </button>
        )}
      </div>

      {recent.length === 0 ? (
        <div className="flex flex-col items-center justify-center rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] px-6 py-14 text-center">
          <span className="inline-flex h-12 w-12 items-center justify-center rounded-md border border-[#DEDCD5] bg-white text-[#226192]">
            <FileUp className="h-5 w-5" />
          </span>
          <h3 className="mt-4 font-display text-xl font-semibold text-[#202A33]">
            No documents uploaded yet
          </h3>
          <p className="mt-2 max-w-md text-sm leading-relaxed text-[#6D747A]">
            Upload your first PDF to inspect extracted text, tables, and figures, compare chunking strategies, and start a grounded AI conversation.
          </p>
          <button
            type="button"
            onClick={onUploadPdf}
            className="mt-6 inline-flex min-h-[44px] items-center gap-2 rounded-md bg-[#226192] px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-[#1a4c73]"
          >
            <FileUp className="h-4 w-4" />
            Upload PDF
          </button>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {recent.map((doc) => {
            const uploadedDate = formatDate(doc.created_at)
            const isWarning = doc.status === 'completed_with_warnings'
            return (
              <div
                key={doc.document_id}
                className="flex flex-col justify-between rounded-lg border border-[#DEDCD5] bg-white p-5 transition hover:border-[#226192]"
              >
                <div>
                  <div className="flex items-start justify-between gap-3">
                    <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-[#F8F7F4] text-[#226192]">
                      <FileText className="h-4 w-4" />
                    </span>
                    <span
                      className={`rounded px-2 py-0.5 text-[11px] font-semibold ${
                        isWarning
                          ? 'bg-[#EF8557]/15 text-[#b5532a]'
                          : 'bg-[#226192]/10 text-[#226192]'
                      }`}
                    >
                      {isWarning ? 'Processed (Warnings)' : 'Processed'}
                    </span>
                  </div>

                  <h3 className="mt-4 line-clamp-2 text-base font-semibold text-[#202A33]">
                    {doc.document}
                  </h3>

                  <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-[#6D747A]">
                    <span className="inline-flex items-center gap-1">
                      <Layers className="h-3.5 w-3.5 text-[#226192]" />
                      {doc.total_pages} {doc.total_pages === 1 ? 'page' : 'pages'}
                    </span>
                    {uploadedDate && (
                      <span className="inline-flex items-center gap-1">
                        <Calendar className="h-3.5 w-3.5 text-[#6D747A]" />
                        {uploadedDate}
                      </span>
                    )}
                  </div>
                </div>

                <div className="mt-5 border-t border-[#DEDCD5] pt-4">
                  <button
                    type="button"
                    onClick={() => onOpenDocument(doc.document_id)}
                    className="inline-flex w-full items-center justify-center gap-2 rounded-md bg-[#226192] px-4 py-2 text-xs font-semibold text-white transition hover:bg-[#1a4c73]"
                  >
                    Open Document
                    <ArrowRight className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            )
          })}
        </div>
      )}
    </section>
  )
}
