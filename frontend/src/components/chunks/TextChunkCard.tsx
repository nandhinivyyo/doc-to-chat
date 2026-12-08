import React from 'react'
import { ArrowDown, Maximize2 } from 'lucide-react'
import type { ChunkItem } from '../../types/document'

interface TextChunkCardProps {
  chunk: ChunkItem
  methodLabel: string
  previousChunk?: ChunkItem
  onInspect: (chunk: ChunkItem) => void
}

function getOverlapText(prev: ChunkItem | undefined, current: ChunkItem): string | null {
  if (!prev || prev.page !== current.page) return null
  const overlapChars = Number(current.metadata.overlap_chars ?? 0)
  if (!overlapChars || overlapChars <= 0) return null

  const candidate = current.content.slice(0, overlapChars)
  if (candidate && prev.content.endsWith(candidate)) {
    return candidate
  }
  return null
}

export const TextChunkCard: React.FC<TextChunkCardProps> = ({
  chunk,
  methodLabel,
  previousChunk,
  onInspect,
}) => {
  const sectionHeading =
    typeof chunk.metadata.section_heading === 'string' && chunk.metadata.section_heading
      ? chunk.metadata.section_heading
      : null

  const pagesList = Array.isArray(chunk.metadata.pages)
    ? (chunk.metadata.pages as number[])
    : null

  const pageDisplay =
    pagesList && pagesList.length > 1
      ? `Pages ${pagesList[0]}–${pagesList[pagesList.length - 1]}`
      : `Page ${chunk.page}`

  const isSlidingWindow = chunk.chunking_method === 'sliding_window'
  const overlapChars = Number(chunk.metadata.overlap_chars ?? 0)
  const overlapSnippet = isSlidingWindow ? getOverlapText(previousChunk, chunk) : null

  return (
    <article className="rounded-lg border border-[#DEDCD5] bg-white p-5 transition hover:border-[#226192]/50">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2.5 border-b border-[#DEDCD5] pb-3 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <span className="rounded bg-[#226192]/10 px-2 py-0.5 font-mono font-semibold text-[#226192]">
            {chunk.chunk_id}
          </span>
          <span className="rounded border border-[#DEDCD5] bg-[#F8F7F4] px-2 py-0.5 font-medium text-[#202A33]">
            {pageDisplay}
          </span>
          <span className="text-[#6D747A]">{methodLabel}</span>
          {sectionHeading && (
            <span className="rounded bg-[#F8F7F4] px-2 py-0.5 font-medium text-[#202A33]">
              {sectionHeading}
            </span>
          )}
          {isSlidingWindow && overlapChars > 0 && (
            <span className="rounded bg-[#EF8557]/15 px-2 py-0.5 font-medium text-[#b5532a]">
              Overlap: {overlapChars} chars
            </span>
          )}
        </div>

        <div className="flex items-center gap-3">
          <span className="text-[#6D747A]">{chunk.content.length} chars</span>
          <button
            type="button"
            onClick={() => onInspect(chunk)}
            className="inline-flex items-center gap-1 rounded-md border border-[#DEDCD5] bg-[#F8F7F4] px-2.5 py-1 text-xs font-semibold text-[#202A33] hover:border-[#226192] hover:bg-white"
          >
            <Maximize2 className="h-3 w-3 text-[#226192]" />
            Inspect
          </button>
        </div>
      </div>

      {overlapSnippet && (
        <div className="mb-3 rounded-md border border-[#EF8557]/40 bg-[#EF8557]/10 p-3 text-xs text-[#202A33]">
          <div className="mb-1 flex flex-wrap items-center gap-1.5 font-semibold text-[#b5532a]">
            <span>From {previousChunk?.chunk_id}</span>
            <ArrowDown className="h-3.5 w-3.5" />
            <span>Overlap ({overlapSnippet.length} chars)</span>
          </div>
          <p className="line-clamp-2 whitespace-pre-wrap font-mono text-[11px] text-[#6D747A]">
            {overlapSnippet}
          </p>
        </div>
      )}

      <p className="whitespace-pre-wrap text-sm leading-relaxed text-[#202A33]">
        {chunk.content}
      </p>
    </article>
  )
}
