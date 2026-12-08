import React, { useState } from 'react'
import { ChevronDown, ChevronUp, ExternalLink, FileText } from 'lucide-react'
import type { RagSourceReference } from '../../types/document'

interface ChatSourceReferencesProps {
  sources: RagSourceReference[]
  onOpenPdfAtPage?: (pageNumber: number, documentId?: string) => void
  defaultExpanded?: boolean
}

export const ChatSourceReferences: React.FC<ChatSourceReferencesProps> = ({
  sources,
  onOpenPdfAtPage,
  defaultExpanded = false,
}) => {
  const [isExpanded, setIsExpanded] = useState(defaultExpanded)

  if (!sources || sources.length === 0) return null

  return (
    <div className="mt-3.5 border-t border-[#DEDCD5] pt-3">
      <button
        type="button"
        onClick={() => setIsExpanded((prev) => !prev)}
        aria-expanded={isExpanded}
        className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#226192] transition hover:text-[#1a4c73]"
      >
        <FileText className="h-3.5 w-3.5" />
        <span>Sources ({sources.length})</span>
        {isExpanded ? (
          <ChevronUp className="h-3.5 w-3.5" />
        ) : (
          <ChevronDown className="h-3.5 w-3.5" />
        )}
      </button>

      {isExpanded && (
        <ul className="mt-2.5 space-y-1.5">
          {sources.map((src) => {
            const label =
              src.section_heading ??
              (src.content_type === 'table'
                ? 'Table Reference'
                : src.content_type === 'image'
                  ? 'Extracted Figure'
                  : 'Document Passage')

            return (
              <li
                key={`${src.document_id ?? 'cur'}-${src.chunking_method}-${src.chunk_id}-${src.rank}`}
                className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[#DEDCD5] bg-[#F8F7F4] px-3 py-2 text-xs"
              >
                <div className="flex min-w-0 flex-wrap items-center gap-2">
                  {src.document_name && (
                    <span
                      className="max-w-[180px] truncate rounded border border-[#DEDCD5] bg-white px-2 py-0.5 font-medium text-[#202A33]"
                      title={src.document_name}
                    >
                      {src.document_name}
                    </span>
                  )}
                  <span className="rounded bg-[#226192]/10 px-2 py-0.5 font-semibold text-[#226192]">
                    Page {src.page}
                  </span>
                  <span className="font-mono text-[11px] text-[#6D747A]">{src.chunk_id}</span>
                  <span className="truncate font-medium text-[#202A33]">{label}</span>
                </div>

                {onOpenPdfAtPage && (
                  <button
                    type="button"
                    onClick={() =>
                      onOpenPdfAtPage(src.page, src.document_id ?? undefined)
                    }
                    className="inline-flex shrink-0 items-center gap-1 text-[11px] font-semibold text-[#226192] hover:underline"
                  >
                    View page
                    <ExternalLink className="h-3 w-3" />
                  </button>
                )}
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
