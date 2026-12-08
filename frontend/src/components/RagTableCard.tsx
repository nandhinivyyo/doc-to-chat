import React from 'react'
import { Table2 } from 'lucide-react'
import type { RagTableAttachment } from '../types/document'

interface RagTableCardProps {
  table: RagTableAttachment
}

export const RagTableCard: React.FC<RagTableCardProps> = ({ table }) => {
  const titleLabel = table.table_number ?? table.table_id
  const headers = table.headers ?? []
  const rows = table.rows ?? []
  const footnotes = table.footnotes ?? []
  const rawPageLabel = table.page_range ?? `Page ${table.page_number}`
  const pageLabel = rawPageLabel.startsWith('Pages ')
    ? `Complete Table (${rawPageLabel})`
    : rawPageLabel

  return (
    <div className="mt-3 rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] p-4">
      <div className="mb-2.5 flex flex-wrap items-center gap-2 text-xs">
        <span className="inline-flex items-center gap-1.5 rounded bg-[#226192]/10 px-2.5 py-0.5 font-semibold text-[#226192]">
          <Table2 className="h-3.5 w-3.5" />
          {titleLabel}
        </span>
        <span className="rounded border border-[#DEDCD5] bg-white px-2 py-0.5 font-medium text-[#202A33]">
          {pageLabel}
        </span>
        {table.document_name && (
          <span
            className="max-w-[220px] truncate rounded border border-[#DEDCD5] bg-white px-2 py-0.5 font-medium text-[#6D747A]"
            title={table.document_name}
          >
            {table.document_name}
          </span>
        )}
        {table.section_heading && (
          <span className="text-[#6D747A]">{table.section_heading}</span>
        )}
        <span className="ml-auto text-[11px] text-[#6D747A]">
          {rows.length} rows × {headers.length} columns
        </span>
      </div>

      {table.caption && (
        <p className="mb-3 text-xs font-semibold leading-snug text-[#202A33]">
          {table.caption}
        </p>
      )}

      {headers.length === 0 && rows.length === 0 ? (
        <p className="text-xs text-[#6D747A]">No table rows available.</p>
      ) : (
        <div className="overflow-x-auto rounded-md border border-[#DEDCD5] bg-white">
          <table className="min-w-full divide-y divide-[#DEDCD5] text-xs">
            {headers.length > 0 && (
              <thead className="bg-[#F8F7F4]">
                <tr>
                  {headers.map((header, idx) => (
                    <th
                      key={idx}
                      scope="col"
                      className="whitespace-nowrap px-3.5 py-2.5 text-left font-semibold text-[#202A33]"
                    >
                      {header || '—'}
                    </th>
                  ))}
                </tr>
              </thead>
            )}
            <tbody className="divide-y divide-[#DEDCD5] bg-white">
              {rows.map((row, rIdx) => (
                <tr key={rIdx} className="hover:bg-[#F8F7F4]/60">
                  {row.map((cell, cIdx) => (
                    <td key={cIdx} className="px-3.5 py-2 align-top text-[#202A33]">
                      {cell || <span className="text-[#9BA1A6]">—</span>}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {footnotes.length > 0 && (
        <div className="mt-3 space-y-1 border-t border-[#DEDCD5] pt-2.5 text-[11px] text-[#6D747A]">
          {footnotes.map((note, idx) => (
            <p key={idx} className="leading-relaxed">
              {note}
            </p>
          ))}
        </div>
      )}
    </div>
  )
}
