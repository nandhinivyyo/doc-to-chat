import React, { useState } from 'react'
import { Code2, FileText, Table2 } from 'lucide-react'
import type { ChunkItem } from '../../types/document'

interface TableChunksViewProps {
  tables: ChunkItem[]
}

export const TableChunksView: React.FC<TableChunksViewProps> = ({ tables }) => {
  const [rawTextMode, setRawTextMode] = useState<Record<string, boolean>>({})

  if (tables.length === 0) {
    return (
      <div className="rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] p-8 text-center text-sm text-[#6D747A]">
        No table chunks match the current filter for this document.
      </div>
    )
  }

  return (
    <div className="space-y-4">
      {tables.map((chunk) => {
        const tableId = String(chunk.metadata.table_id ?? chunk.chunk_id)
        const tableNumber =
          typeof chunk.metadata.table_number === 'string' && chunk.metadata.table_number
            ? chunk.metadata.table_number
            : null
        const caption =
          typeof chunk.metadata.caption === 'string' && chunk.metadata.caption
            ? chunk.metadata.caption
            : null
        const sectionHeading =
          typeof chunk.metadata.section_heading === 'string' && chunk.metadata.section_heading
            ? chunk.metadata.section_heading
            : null
        const documentName =
          typeof chunk.metadata.document_name === 'string' && chunk.metadata.document_name
            ? chunk.metadata.document_name
            : null
        const pageRange =
          typeof chunk.metadata.page_range === 'string' && chunk.metadata.page_range
            ? chunk.metadata.page_range
            : `Page ${chunk.page}`
        const isMergedMultiPage =
          (Array.isArray(chunk.metadata.pages) && chunk.metadata.pages.length > 1) ||
          pageRange.startsWith('Pages ')
        const displayPageLabel = isMergedMultiPage ? `Complete Table (${pageRange})` : pageRange
        const extractor = String(chunk.metadata.extraction_method ?? 'unknown')
        const headers = Array.isArray(chunk.metadata.headers)
          ? (chunk.metadata.headers as string[])
          : []
        const rows = Array.isArray(chunk.metadata.rows)
          ? (chunk.metadata.rows as string[][])
          : []
        const showRaw = Boolean(rawTextMode[chunk.chunk_id])

        return (
          <div
            key={chunk.chunk_id}
            className="rounded-lg border border-[#DEDCD5] bg-white p-5"
          >
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="inline-flex items-center gap-1 rounded bg-[#226192]/10 px-2.5 py-1 font-semibold text-[#226192]">
                  <Table2 className="h-3.5 w-3.5" />
                  {tableNumber ?? tableId}
                </span>
                <span className="rounded border border-[#DEDCD5] bg-[#F8F7F4] px-2 py-0.5 font-medium text-[#202A33]">
                  {displayPageLabel}
                </span>
                {documentName && (
                  <span
                    className="inline-flex max-w-[220px] items-center gap-1 truncate rounded border border-[#DEDCD5] bg-[#F8F7F4] px-2 py-0.5 font-medium text-[#6D747A]"
                    title={documentName}
                  >
                    <FileText className="h-3 w-3 shrink-0" />
                    <span className="truncate">{documentName}</span>
                  </span>
                )}
                <span className="text-[#6D747A]">
                  Extractor: {extractor} · {rows.length} rows × {headers.length} columns
                </span>
              </div>

              <button
                type="button"
                onClick={() =>
                  setRawTextMode((prev) => ({
                    ...prev,
                    [chunk.chunk_id]: !prev[chunk.chunk_id],
                  }))
                }
                className="inline-flex items-center gap-1 rounded-md border border-[#DEDCD5] bg-[#F8F7F4] px-2.5 py-1 text-xs font-semibold text-[#202A33] hover:border-[#226192]"
              >
                <Code2 className="h-3.5 w-3.5 text-[#226192]" />
                {showRaw ? 'Show HTML Table' : 'Show Chunk Text'}
              </button>
            </div>

            {(caption || sectionHeading) && (
              <div className="mb-3 space-y-0.5">
                {caption && (
                  <p className="text-xs font-semibold text-[#202A33]">{caption}</p>
                )}
                {sectionHeading && sectionHeading !== caption && (
                  <p className="text-[11px] text-[#6D747A]">Section: {sectionHeading}</p>
                )}
              </div>
            )}

            {showRaw ? (
              <pre className="overflow-x-auto rounded-md bg-[#202A33] p-3 text-xs text-[#F8F7F4]">
                {chunk.content}
              </pre>
            ) : (
              <div className="overflow-x-auto rounded-md border border-[#DEDCD5]">
                <table className="min-w-full divide-y divide-[#DEDCD5] text-xs">
                  <thead className="bg-[#F8F7F4]">
                    <tr>
                      {headers.map((header, idx) => (
                        <th
                          key={idx}
                          className="px-3 py-2 text-left font-semibold text-[#202A33]"
                        >
                          {header || '—'}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#DEDCD5] bg-white">
                    {rows.map((row, rIdx) => (
                      <tr key={rIdx} className="hover:bg-[#F8F7F4]/60">
                        {row.map((cell, cIdx) => (
                          <td key={cIdx} className="px-3 py-2 align-top text-[#202A33]">
                            {cell || <span className="text-[#9BA1A6]">—</span>}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}
