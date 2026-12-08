import React from 'react'
import { FileText, Image as ImageIcon, Layers, Link2, Table2, X } from 'lucide-react'
import type { ChunkItem } from '../../types/document'

interface ChunkInspectorModalProps {
  chunk: ChunkItem | null
  methodLabel: string
  relatedTables: ChunkItem[]
  relatedImages: ChunkItem[]
  onClose: () => void
}

export const ChunkInspectorModal: React.FC<ChunkInspectorModalProps> = ({
  chunk,
  methodLabel,
  relatedTables,
  relatedImages,
  onClose,
}) => {
  if (!chunk) return null

  const sectionHeading =
    typeof chunk.metadata.section_heading === 'string' && chunk.metadata.section_heading
      ? chunk.metadata.section_heading
      : 'General Document Content'

  const pagesList = Array.isArray(chunk.metadata.pages)
    ? (chunk.metadata.pages as number[])
    : [chunk.page]

  const sourceIds = Array.isArray(chunk.metadata.source_content_ids)
    ? (chunk.metadata.source_content_ids as string[])
    : []

  const pageTables = relatedTables.filter((t) => pagesList.includes(t.page))
  const pageImages = relatedImages.filter((img) => pagesList.includes(img.page))
  const wordCount = chunk.content.trim() ? chunk.content.trim().split(/\s+/).length : 0

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`Inspect chunk ${chunk.chunk_id}`}
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#202A33]/60 p-4 backdrop-blur-[1px]"
      onClick={onClose}
    >
      <div
        className="max-h-[88vh] w-full max-w-3xl overflow-y-auto rounded-lg border border-[#DEDCD5] bg-white p-6"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Inspector Header */}
        <div className="flex items-start justify-between gap-4 border-b border-[#DEDCD5] pb-4">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#226192]">
              Chunk Inspector
            </p>
            <h3 className="mt-1 font-mono text-lg font-semibold text-[#202A33]">
              {chunk.chunk_id}
            </h3>
            <p className="mt-0.5 text-xs text-[#6D747A]">
              {methodLabel} · Source Page{pagesList.length > 1 ? 's' : ''}{' '}
              {pagesList.length > 1
                ? `${pagesList[0]}–${pagesList[pagesList.length - 1]}`
                : chunk.page}{' '}
              · {chunk.content.length} chars · {wordCount} words
            </p>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close chunk inspector"
            className="rounded-md border border-[#DEDCD5] bg-[#F8F7F4] p-2 text-[#202A33] hover:border-[#226192]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="mt-5 space-y-5">
          {/* Structured Attribute Strip */}
          <dl className="grid grid-cols-1 gap-3 rounded-md border border-[#DEDCD5] bg-[#F8F7F4] p-4 text-xs sm:grid-cols-3">
            <div>
              <dt className="inline-flex items-center gap-1 text-[#6D747A]">
                <Layers className="h-3.5 w-3.5 text-[#226192]" />
                Method
              </dt>
              <dd className="mt-1 font-semibold text-[#202A33]">{methodLabel}</dd>
            </div>
            <div>
              <dt className="inline-flex items-center gap-1 text-[#6D747A]">
                <FileText className="h-3.5 w-3.5 text-[#226192]" />
                Source Page
              </dt>
              <dd className="mt-1 font-semibold text-[#202A33]">Page {chunk.page}</dd>
            </div>
            <div>
              <dt className="text-[#6D747A]">Section Heading</dt>
              <dd className="mt-1 font-semibold text-[#202A33]">{sectionHeading}</dd>
            </div>
          </dl>

          {/* Complete Untruncated Chunk Text */}
          <div>
            <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-[#6D747A]">
              Complete Chunk Content
            </p>
            <div className="whitespace-pre-wrap rounded-md border border-[#DEDCD5] bg-[#F8F7F4] p-4 text-sm leading-relaxed text-[#202A33]">
              {chunk.content}
            </div>
          </div>

          {/* Relationships to Extracted Content */}
          {(sourceIds.length > 0 || pageTables.length > 0 || pageImages.length > 0) && (
            <div className="rounded-md border border-[#DEDCD5] bg-[#F8F7F4] p-4">
              <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-[#226192]">
                <Link2 className="h-3.5 w-3.5" />
                <span>Relationships to Extracted Content</span>
              </div>

              <div className="mt-3 space-y-2.5 text-xs">
                {sourceIds.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-medium text-[#6D747A]">Source Text Blocks:</span>
                    {sourceIds.map((id) => (
                      <span
                        key={id}
                        className="rounded border border-[#DEDCD5] bg-white px-2 py-0.5 font-mono text-[11px] text-[#202A33]"
                      >
                        {id}
                      </span>
                    ))}
                  </div>
                )}

                {pageTables.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="inline-flex items-center gap-1 font-medium text-[#6D747A]">
                      <Table2 className="h-3.5 w-3.5 text-[#226192]" />
                      Tables on Page {chunk.page}:
                    </span>
                    {pageTables.map((t) => (
                      <span
                        key={t.chunk_id}
                        className="rounded border border-[#DEDCD5] bg-white px-2 py-0.5 font-mono text-[11px] text-[#226192]"
                      >
                        {String(t.metadata.table_id ?? t.chunk_id)}
                      </span>
                    ))}
                  </div>
                )}

                {pageImages.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="inline-flex items-center gap-1 font-medium text-[#6D747A]">
                      <ImageIcon className="h-3.5 w-3.5 text-[#EF8557]" />
                      Figures on Page {chunk.page}:
                    </span>
                    {pageImages.map((img) => (
                      <span
                        key={img.chunk_id}
                        className="rounded border border-[#DEDCD5] bg-white px-2 py-0.5 font-mono text-[11px] text-[#202A33]"
                      >
                        {String(img.metadata.image_id ?? img.chunk_id)}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Raw Structured Metadata */}
          <div>
            <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-[#6D747A]">
              Chunk Metadata
            </p>
            <pre className="overflow-x-auto rounded-md border border-[#DEDCD5] bg-[#202A33] p-4 text-xs text-[#F8F7F4]">
              {JSON.stringify(chunk.metadata, null, 2)}
            </pre>
          </div>
        </div>
      </div>
    </div>
  )
}
