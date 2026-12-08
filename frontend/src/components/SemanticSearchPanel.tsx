import React, { useEffect, useState } from 'react'
import { Loader2, Search } from 'lucide-react'
import { searchDocument } from '../services/api'
import type {
  ChunkingSelectionStatusResponse,
  SemanticSearchResponse,
} from '../types/document'

interface SemanticSearchPanelProps {
  documentId: string
  documentName: string
  activeSelection?: ChunkingSelectionStatusResponse | null
  defaultTopK?: number
}

const METHOD_LABELS: Record<string, string> = {
  fixed_size: 'Fixed-Size',
  token_based: 'Token-Based',
  sentence_based: 'Sentence-Based',
  paragraph_based: 'Paragraph-Based',
  recursive: 'Recursive',
  sliding_window: 'Sliding Window',
  semantic: 'Semantic',
  structure_section: 'Structure / Section-Based',
  table: 'Tables',
  tables: 'Tables',
}

type SearchScope = 'selected' | 'tables'

export const SemanticSearchPanel: React.FC<SemanticSearchPanelProps> = ({
  documentId,
  documentName,
  activeSelection,
  defaultTopK = 5,
}) => {
  const [query, setQuery] = useState('')
  const [topK, setTopK] = useState<number>(defaultTopK)

  useEffect(() => {
    setTopK(defaultTopK)
  }, [defaultTopK])
  const [searchScope, setSearchScope] = useState<SearchScope>('selected')
  const [isSearching, setIsSearching] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [response, setResponse] = useState<SemanticSearchResponse | null>(null)

  const selectedMethodValue = activeSelection?.selected_method ?? ''
  const selectedMethodLabel =
    activeSelection?.selected_method_label ??
    (selectedMethodValue ? METHOD_LABELS[selectedMethodValue] ?? selectedMethodValue : null)

  useEffect(() => {
    setResponse(null)
    setError(null)
  }, [documentId])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    const trimmed = query.trim()
    if (!trimmed) {
      setError('Please enter a search query.')
      return
    }

    setIsSearching(true)
    setError(null)
    try {
      const chosenMethod =
        searchScope === 'tables' ? 'tables' : selectedMethodValue || undefined
      const payload = {
        query: trimmed,
        top_k: topK,
        ...(chosenMethod ? { chunking_method: chosenMethod } : {}),
      }
      const res = await searchDocument(documentId, payload)
      setResponse(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Semantic search failed.')
      setResponse(null)
    } finally {
      setIsSearching(false)
    }
  }

  return (
    <section
      id="semantic-search"
      aria-label="Semantic Search"
      className="min-w-0 rounded-xl border border-[#DEDCD5] bg-white p-5 shadow-sm"
    >
      <div className="flex flex-col gap-1 sm:flex-row sm:items-center sm:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-base font-semibold text-[#202A33]">
              Semantic Search
            </h2>
            {activeSelection?.has_selection && activeSelection.selected_method_label && (
              <span className="rounded-full border border-[#C6DCEB] bg-[#EEF5FA] px-2.5 py-0.5 text-[11px] font-semibold text-[#226192]">
                Active Index: {activeSelection.selected_method_label} (
                {activeSelection.active_index_vector_count} vectors)
              </span>
            )}
          </div>
          <p className="mt-1 break-words text-xs text-[#6D747A]">
            Search FAISS embeddings for <span className="break-all font-medium text-[#202A33]">{documentName}</span> using{' '}
            <code className="rounded bg-[#F8F7F4] px-1 py-0.5 text-[11px] text-[#202A33]">
              all-MiniLM-L6-v2
            </code>{' '}
            cosine similarity (chunk retrieval only, no LLM answer generation).
          </p>
        </div>
      </div>

      <form onSubmit={(e) => void handleSubmit(e)} className="mt-4 flex min-w-0 flex-col gap-3 lg:flex-row">
        <div className="relative min-w-0 flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#6D747A]" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Ask about this document..."
            aria-label="Semantic search query"
            className="w-full rounded-lg border border-[#DEDCD5] bg-white py-2 pl-9 pr-3 text-sm text-[#202A33] placeholder:text-[#8A9197] focus:border-[#226192] focus:outline-none"
          />
        </div>

        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <select
            value={topK}
            onChange={(e) => setTopK(Number(e.target.value))}
            aria-label="Top K results"
            className="rounded-lg border border-[#DEDCD5] bg-white px-3 py-2 text-sm text-[#202A33] focus:border-[#226192] focus:outline-none"
          >
            <option value={3}>Top 3</option>
            <option value={5}>Top 5</option>
            <option value={10}>Top 10</option>
          </select>

          <select
            value={searchScope}
            onChange={(e) => setSearchScope(e.target.value as SearchScope)}
            aria-label="Vector store scope"
            className="min-w-0 w-full max-w-full rounded-lg border border-[#DEDCD5] bg-white px-3 py-2 text-sm text-[#202A33] focus:border-[#226192] focus:outline-none sm:w-auto"
          >
            <option value="selected">
              {selectedMethodLabel
                ? `Selected Chunk (${selectedMethodLabel}) Only`
                : 'Selected Chunk Type Only'}
            </option>
            <option value="tables">Tables Only</option>
          </select>

          <button
            type="submit"
            disabled={isSearching}
            className="inline-flex items-center gap-1.5 rounded-lg bg-[#226192] px-4 py-2 text-sm font-semibold text-white transition hover:bg-[#1B4E75] disabled:opacity-60"
          >
            {isSearching ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                Searching...
              </>
            ) : (
              <>
                <Search className="h-4 w-4" />
                Search
              </>
            )}
          </button>
        </div>
      </form>

      {error && (
        <div
          role="alert"
          className="mt-3 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700"
        >
          {error}
        </div>
      )}

      {response && (
        <div className="mt-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#DEDCD5] pb-2 text-xs text-[#6D747A]">
            <span>
              Showing top <span className="font-semibold text-[#202A33]">{response.results.length}</span>{' '}
              of {response.total_candidates} candidates across{' '}
              <span className="font-medium text-[#202A33]">{response.searched_stores.length}</span>{' '}
              FAISS store(s)
              {response.active_chunking_method && (
                <>
                  {' · Active Method: '}
                  <span className="font-semibold text-[#226192]">
                    {METHOD_LABELS[response.active_chunking_method] ??
                      response.active_chunking_method}
                  </span>
                </>
              )}
            </span>
            <span className="text-[11px] text-[#6D747A]">Model: {response.model}</span>
          </div>

          {response.results.length === 0 ? (
            <p className="py-4 text-center text-sm text-[#6D747A]">
              No matching chunks found in the selected vector store(s).
            </p>
          ) : (
            <div className="space-y-3">
              {response.results.map((item) => (
                <article
                  key={`${item.chunking_method}-${item.chunk_id}-${item.rank}`}
                  className="rounded-lg border border-[#DEDCD5] bg-[#FAF9F6] p-4"
                >
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span className="rounded bg-[#226192] px-2 py-0.5 font-semibold text-white">
                      #{item.rank}
                    </span>
                    <span className="rounded bg-[#E8F2EE] px-2 py-0.5 font-semibold text-[#1F6E58]">
                      Similarity: {item.score.toFixed(4)}
                    </span>
                    <span className="rounded bg-[#EAE6DE] px-2 py-0.5 font-medium text-[#202A33]">
                      Type: {item.content_type === 'table' ? 'Table' : 'Text'}
                    </span>
                    <span className="rounded border border-[#C6DCEB] bg-[#EEF5FA] px-2 py-0.5 font-medium text-[#226192]">
                      Method: {METHOD_LABELS[item.chunking_method] ?? item.chunking_method}
                    </span>
                    <span className="rounded bg-[#FFF0E8] px-2 py-0.5 font-medium text-[#B5532A]">
                      Page: {item.page}
                    </span>
                    {item.section_heading && (
                      <span className="rounded bg-white px-2 py-0.5 text-[#202A33] ring-1 ring-[#DEDCD5]">
                        Section: {item.section_heading}
                      </span>
                    )}
                    <span className="ml-auto font-mono text-[11px] text-[#6D747A]">
                      {item.chunk_id}
                    </span>
                  </div>

                  <pre className="mt-2.5 whitespace-pre-wrap font-sans text-sm leading-relaxed text-[#202A33]">
                    {item.text}
                  </pre>
                </article>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  )
}
