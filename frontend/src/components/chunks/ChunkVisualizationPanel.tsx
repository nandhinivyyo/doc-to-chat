import React, { useCallback, useEffect, useMemo, useState } from 'react'
import { Loader2, RefreshCw, Search, X } from 'lucide-react'
import {
  getChunkSummary,
  getChunkingEvaluation,
  getChunkingSelection,
  getImageChunks,
  getMethodChunks,
  getTableChunks,
  runDocumentChunking,
  selectChunkingMethod,
} from '../../services/api'
import type {
  ChunkItem,
  ChunkMethodName,
  ChunkSummaryResponse,
  ChunkingSelectionStatusResponse,
  DocumentChunkingEvaluationResponse,
  ImageChunksResponse,
  MethodChunkStats,
  MethodChunksResponse,
  TableChunksResponse,
} from '../../types/document'
import { ChunkInspectorModal } from './ChunkInspectorModal'
import { ChunkingEvaluationComparison } from './ChunkingEvaluationComparison'
import { ChunkingRecommendationCard } from './ChunkingRecommendationCard'
import { ImageChunksView } from './ImageChunksView'
import { RelevanceEvaluationSection } from '../analytics/RelevanceEvaluationSection'
import { TableChunksView } from './TableChunksView'
import { TextChunkCard } from './TextChunkCard'

interface ChunkVisualizationPanelProps {
  documentId: string
  documentName: string
  showStudioHeader?: boolean
  onSelectionChange?: (selection: ChunkingSelectionStatusResponse | null) => void
}

type ContentTypeFilter = 'all' | 'text' | 'tables' | 'images'
type MethodSelection = 'all_methods' | ChunkMethodName

const METHOD_OPTIONS: { value: ChunkMethodName; label: string }[] = [
  { value: 'fixed_size', label: 'Fixed-Size' },
  { value: 'token_based', label: 'Token-Based' },
  { value: 'sentence_based', label: 'Sentence-Based' },
  { value: 'paragraph_based', label: 'Paragraph-Based' },
  { value: 'recursive', label: 'Recursive' },
  { value: 'sliding_window', label: 'Sliding Window' },
  { value: 'semantic', label: 'Semantic' },
  { value: 'structure_section', label: 'Structure / Section-Based' },
]

const PAGE_SIZE = 10

function matchesChunkSearch(chunk: ChunkItem, queryLower: string): boolean {
  if (!queryLower) return true
  if (chunk.chunk_id.toLowerCase().includes(queryLower)) return true
  if (chunk.content.toLowerCase().includes(queryLower)) return true
  if (chunk.chunking_method.toLowerCase().includes(queryLower)) return true
  try {
    if (JSON.stringify(chunk.metadata).toLowerCase().includes(queryLower)) return true
  } catch {
    // ignore unserializable metadata
  }
  return false
}

export const ChunkVisualizationPanel: React.FC<ChunkVisualizationPanelProps> = ({
  documentId,
  documentName,
  showStudioHeader = true,
  onSelectionChange,
}) => {
  const [contentType, setContentType] = useState<ContentTypeFilter>('text')
  const [selectedMethod, setSelectedMethod] = useState<MethodSelection>('fixed_size')
  const [currentPage, setCurrentPage] = useState<number>(1)

  const [chunkSearch, setChunkSearch] = useState<string>('')
  const [pageFilter, setPageFilter] = useState<string>('all')
  const [sectionFilter, setSectionFilter] = useState<string>('all')

  const [summary, setSummary] = useState<ChunkSummaryResponse | null>(null)
  const [evaluation, setEvaluation] = useState<DocumentChunkingEvaluationResponse | null>(null)
  const [activeSelection, setActiveSelection] =
    useState<ChunkingSelectionStatusResponse | null>(null)
  const [methodData, setMethodData] = useState<MethodChunksResponse | null>(null)
  const [tableData, setTableData] = useState<TableChunksResponse | null>(null)
  const [imageData, setImageData] = useState<ImageChunksResponse | null>(null)

  const [isLoadingBase, setIsLoadingBase] = useState(false)
  const [isLoadingMethod, setIsLoadingMethod] = useState(false)
  const [isRechunking, setIsRechunking] = useState(false)
  const [isSelectingMethod, setIsSelectingMethod] = useState(false)
  const [selectionError, setSelectionError] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [inspectedChunk, setInspectedChunk] = useState<ChunkItem | null>(null)

  const loadBaseData = useCallback(
    async (docId: string) => {
      setIsLoadingBase(true)
      setError(null)
      setSelectionError(null)
      try {
        const [sumRes, evalRes, selRes, tblRes, imgRes] = await Promise.all([
          getChunkSummary(docId),
          getChunkingEvaluation(docId),
          getChunkingSelection(docId).catch(() => null),
          getTableChunks(docId),
          getImageChunks(docId),
        ])
        let resolvedSel = selRes
        if (!resolvedSel?.has_selection || resolvedSel.is_stale) {
          setIsSelectingMethod(true)
          try {
            resolvedSel = await selectChunkingMethod(docId, {
              selection_type: 'recommended',
              allow_fallback: true,
            })
          } catch (selErr) {
            setSelectionError(
              selErr instanceof Error ? selErr.message : 'Failed to automatically select active method.',
            )
          } finally {
            setIsSelectingMethod(false)
          }
        }

        setSummary(sumRes)
        setEvaluation(evalRes)
        setActiveSelection(resolvedSel)
        onSelectionChange?.(resolvedSel)
        setTableData(tblRes)
        setImageData(imgRes)

        // Default Explorer cleanly to active or recommended method on initial doc load
        const preferred =
          resolvedSel?.selected_method ?? evalRes?.recommendation.recommended_method ?? null
        if (preferred) {
          setSelectedMethod(preferred)
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to load chunk data.')
      } finally {
        setIsLoadingBase(false)
      }
    },
    [onSelectionChange],
  )

  const loadSelectedMethod = useCallback(async (docId: string, method: ChunkMethodName) => {
    setIsLoadingMethod(true)
    setError(null)
    try {
      const res = await getMethodChunks(docId, method)
      setMethodData(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load method chunks.')
    } finally {
      setIsLoadingMethod(false)
    }
  }, [])

  useEffect(() => {
    setCurrentPage(1)
    setChunkSearch('')
    setPageFilter('all')
    setSectionFilter('all')
    setInspectedChunk(null)
    void loadBaseData(documentId)
  }, [documentId, loadBaseData])

  useEffect(() => {
    setCurrentPage(1)
    setPageFilter('all')
    setSectionFilter('all')
    if (selectedMethod !== 'all_methods') {
      void loadSelectedMethod(documentId, selectedMethod)
    }
  }, [documentId, selectedMethod, loadSelectedMethod])

  const handleRechunk = async () => {
    setIsRechunking(true)
    setError(null)
    try {
      await runDocumentChunking(documentId)
      await loadBaseData(documentId)
      if (selectedMethod !== 'all_methods') {
        await loadSelectedMethod(documentId, selectedMethod)
      }
      setCurrentPage(1)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to regenerate chunks.')
    } finally {
      setIsRechunking(false)
    }
  }

  const activeMethodStats: MethodChunkStats | null = useMemo(() => {
    if (selectedMethod === 'all_methods') return null
    return (
      methodData?.stats ??
      summary?.method_stats.find((s) => s.method === selectedMethod) ??
      null
    )
  }, [selectedMethod, methodData, summary])

  const activeMethodLabel = useMemo(() => {
    const found = METHOD_OPTIONS.find((m) => m.value === selectedMethod)
    return found ? found.label : selectedMethod
  }, [selectedMethod])

  const allTextChunks = useMemo(() => methodData?.chunks ?? [], [methodData])

  const availableSections = useMemo(() => {
    const set = new Set<string>()
    for (const c of allTextChunks) {
      const sec =
        typeof c.metadata.section_heading === 'string' && c.metadata.section_heading.trim()
          ? c.metadata.section_heading.trim()
          : null
      if (sec) set.add(sec)
    }
    return Array.from(set)
  }, [allTextChunks])

  const availablePages = useMemo(() => {
    const set = new Set<number>()
    for (const c of allTextChunks) set.add(c.page)
    for (const t of tableData?.tables ?? []) set.add(t.page)
    for (const img of imageData?.images ?? []) set.add(img.page)
    return Array.from(set).sort((a, b) => a - b)
  }, [allTextChunks, tableData, imageData])

  const searchLower = chunkSearch.trim().toLowerCase()

  const filteredTextChunks = useMemo(() => {
    return allTextChunks.filter((c) => {
      if (pageFilter !== 'all' && c.page !== Number(pageFilter)) return false
      if (sectionFilter !== 'all') {
        const sec =
          typeof c.metadata.section_heading === 'string' ? c.metadata.section_heading.trim() : ''
        if (sec !== sectionFilter) return false
      }
      return matchesChunkSearch(c, searchLower)
    })
  }, [allTextChunks, pageFilter, sectionFilter, searchLower])

  const filteredTableChunks = useMemo(() => {
    return (tableData?.tables ?? []).filter((t) => {
      if (pageFilter !== 'all' && t.page !== Number(pageFilter)) return false
      return matchesChunkSearch(t, searchLower)
    })
  }, [tableData, pageFilter, searchLower])

  const filteredImageChunks = useMemo(() => {
    return (imageData?.images ?? []).filter((img) => {
      if (pageFilter !== 'all' && img.page !== Number(pageFilter)) return false
      return matchesChunkSearch(img, searchLower)
    })
  }, [imageData, pageFilter, searchLower])

  const totalFilteredTextChunks = filteredTextChunks.length
  const totalPages = Math.max(1, Math.ceil(totalFilteredTextChunks / PAGE_SIZE))
  const safePage = Math.min(currentPage, totalPages)
  const startIdx = (safePage - 1) * PAGE_SIZE
  const paginatedChunks = filteredTextChunks.slice(startIdx, startIdx + PAGE_SIZE)

  const showText = contentType === 'all' || contentType === 'text'
  const showTables = contentType === 'all' || contentType === 'tables'
  const showImages = contentType === 'all' || contentType === 'images'

  const handleInspectMethod = (method: ChunkMethodName) => {
    setContentType('text')
    setSelectedMethod(method)
    setCurrentPage(1)
    window.setTimeout(() => {
      document.getElementById('chunk-explorer')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }, 50)
  }

  const hasExplorerFilters =
    chunkSearch.trim().length > 0 || pageFilter !== 'all' || sectionFilter !== 'all'

  return (
    <div className="space-y-6">
      {/* Studio Header */}
      {showStudioHeader && (
        <header className="space-y-4 border-b border-[#DEDCD5] pb-6">
          <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#226192]">
                Chunking Studio
              </p>
              <h1 className="mt-1 font-display text-3xl font-semibold text-[#202A33] sm:text-4xl">
                Chunking Studio
              </h1>
              <p className="mt-1.5 max-w-2xl text-sm leading-relaxed text-[#6D747A] sm:text-base">
                Explore, evaluate and optimize how your documents are divided into meaningful knowledge units.
              </p>
            </div>

            <button
              type="button"
              disabled={isRechunking}
              onClick={() => void handleRechunk()}
              className="inline-flex items-center gap-2 self-start rounded-md border border-[#DEDCD5] bg-white px-4 py-2 text-xs font-semibold text-[#202A33] transition hover:border-[#226192] disabled:opacity-50 lg:self-auto"
            >
              <RefreshCw className={`h-3.5 w-3.5 text-[#226192] ${isRechunking ? 'animate-spin' : ''}`} />
              {isRechunking ? 'Regenerating Chunks...' : 'Re-run Chunking'}
            </button>
          </div>

          {/* Live Telemetry Summary Strip */}
          <dl className="grid grid-cols-2 gap-4 rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] p-4 text-xs sm:grid-cols-3 lg:grid-cols-5">
            <div className="min-w-0">
              <dt className="font-medium text-[#6D747A]">Selected Document</dt>
              <dd className="mt-1 truncate font-semibold text-[#202A33]" title={documentName}>
                {documentName}
              </dd>
            </div>

            <div>
              <dt className="font-medium text-[#6D747A]">Page Count</dt>
              <dd className="mt-1 font-semibold text-[#202A33]">
                {summary ? `${summary.total_pages} pages` : 'Loading...'}
              </dd>
            </div>

            <div>
              <dt className="font-medium text-[#6D747A]">Active Chunking Method</dt>
              <dd className="mt-1 font-semibold text-[#226192]">
                {activeSelection?.has_selection
                  ? activeSelection.selected_method_label
                  : 'Not selected'}
              </dd>
            </div>

            <div>
              <dt className="font-medium text-[#6D747A]">Evaluated Methods</dt>
              <dd className="mt-1 font-semibold text-[#202A33]">
                {evaluation ? `${evaluation.methods.length} strategies` : 'Loading...'}
              </dd>
            </div>

            <div className="col-span-2 sm:col-span-1">
              <dt className="font-medium text-[#6D747A]">Active Index Status</dt>
              <dd className="mt-1 font-semibold capitalize text-[#202A33]">
                {activeSelection?.has_selection
                  ? `${activeSelection.embedding_status} (${activeSelection.active_index_vector_count} vectors)`
                  : 'Unindexed'}
              </dd>
            </div>
          </dl>
        </header>
      )}

      {error && (
        <div className="rounded-lg border border-[#EF8557] bg-[#EF8557]/10 px-4 py-3 text-sm text-[#9c3e18]">
          {error}
        </div>
      )}

      {isLoadingBase ? (
        <div className="flex items-center justify-center gap-2 rounded-lg border border-[#DEDCD5] bg-white py-14 text-sm text-[#6D747A]">
          <Loader2 className="h-5 w-5 animate-spin text-[#226192]" />
          <span>Loading Chunking Studio data and quality evaluation...</span>
        </div>
      ) : (
        <>
          {/* Section 4 & 5: Recommended Method & Eight-Method Comparison */}
          {evaluation && (
            <>
              <ChunkingRecommendationCard
                documentName={documentName}
                recommendation={evaluation.recommendation}
                activeSelection={activeSelection}
                isSelecting={isSelectingMethod}
                selectionError={selectionError}
                onInspectRecommended={handleInspectMethod}
              />

              <ChunkingEvaluationComparison
                methods={evaluation.methods}
                recommendedMethod={evaluation.recommendation.recommended_method}
                activeMethod={activeSelection?.has_selection ? activeSelection.selected_method : null}
                isActiveStale={Boolean(activeSelection?.is_stale)}
                selectedMethod={selectedMethod}
                onSelectMethod={handleInspectMethod}
              />

              <RelevanceEvaluationSection
                documentId={documentId}
                documentName={documentName}
                onSelectInspectMethod={handleInspectMethod}
                onEvaluationCompleted={() => {
                  void getChunkingSelection(documentId)
                    .then((sel) => {
                      setActiveSelection(sel)
                      onSelectionChange?.(sel)
                    })
                    .catch(() => {})
                }}
              />
            </>
          )}

          {/* Section 6: Dedicated Chunk Explorer */}
          <section
            id="chunk-explorer"
            aria-label="Chunk Explorer"
            className="space-y-5 rounded-lg border border-[#DEDCD5] bg-white p-6"
          >
            <div className="flex flex-col gap-3 border-b border-[#DEDCD5] pb-4 lg:flex-row lg:items-end lg:justify-between">
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#226192]">
                  Passage Inspection
                </p>
                <h2 className="mt-1 font-display text-2xl font-semibold text-[#202A33]">
                  Chunk Explorer
                </h2>
                <p className="mt-1 text-xs text-[#6D747A] sm:text-sm">
                  Filter and inspect generated text chunks, structured tables, and meaningful document figures.
                </p>
              </div>

              {showText && (
                <div className="flex flex-wrap items-center gap-2">
                  <label
                    htmlFor="chunk-method-select"
                    className="text-xs font-semibold uppercase tracking-wide text-[#6D747A]"
                  >
                    Method:
                  </label>
                  <select
                    id="chunk-method-select"
                    value={selectedMethod}
                    onChange={(e) => {
                      setSelectedMethod(e.target.value as MethodSelection)
                      setCurrentPage(1)
                    }}
                    className="rounded-md border border-[#DEDCD5] bg-[#F8F7F4] px-3 py-2 text-xs font-semibold text-[#202A33] focus:border-[#226192] focus:outline-none"
                  >
                    <option value="all_methods">All Methods Summary Table</option>
                    {METHOD_OPTIONS.map((opt) => {
                      const count = summary?.method_stats.find(
                        (s) => s.method === opt.value,
                      )?.chunk_count
                      return (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                          {count !== undefined ? ` (${count})` : ''}
                        </option>
                      )
                    })}
                  </select>
                </div>
              )}
            </div>

            {/* Explorer Filter Toolbar: Chunk Type, Search, Page, Section */}
            <div className="flex flex-col gap-3 rounded-md border border-[#DEDCD5] bg-[#F8F7F4] p-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="mr-1 text-xs font-semibold uppercase tracking-wide text-[#6D747A]">
                    Type:
                  </span>
                  {(
                    [
                      { id: 'all', label: 'All' },
                      { id: 'text', label: 'Text' },
                      {
                        id: 'tables',
                        label: `Tables (${summary?.table_chunks_count ?? tableData?.table_chunks_count ?? 0})`,
                      },
                      {
                        id: 'images',
                        label: `Images (${summary?.image_chunks_count ?? imageData?.image_chunks_count ?? 0})`,
                      },
                    ] as { id: ContentTypeFilter; label: string }[]
                  ).map((tab) => (
                    <button
                      key={tab.id}
                      type="button"
                      onClick={() => setContentType(tab.id)}
                      className={`rounded-md px-3 py-1.5 text-xs font-semibold transition ${
                        contentType === tab.id
                          ? 'bg-[#226192] text-white'
                          : 'border border-[#DEDCD5] bg-white text-[#202A33] hover:border-[#226192]'
                      }`}
                    >
                      {tab.label}
                    </button>
                  ))}
                </div>

                {activeMethodStats && selectedMethod !== 'all_methods' && showText && (
                  <span className="text-xs text-[#6D747A]">
                    <strong className="text-[#202A33]">{activeMethodStats.chunk_count}</strong> total
                    chunks · avg{' '}
                    <strong className="text-[#202A33]">{activeMethodStats.avg_chunk_length}</strong>{' '}
                    chars ({activeMethodStats.min_chunk_length}–{activeMethodStats.max_chunk_length})
                  </span>
                )}
              </div>

              {/* Search, Page & Section Filters */}
              <div className="grid grid-cols-1 gap-3 border-t border-[#DEDCD5] pt-3 md:grid-cols-12">
                <div className="relative min-w-0 md:col-span-6">
                  <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#6D747A]" />
                  <input
                    type="text"
                    value={chunkSearch}
                    onChange={(e) => {
                      setChunkSearch(e.target.value)
                      setCurrentPage(1)
                    }}
                    placeholder="Search chunks by text, ID, or metadata..."
                    aria-label="Search chunks by text or metadata"
                    className="w-full rounded-md border border-[#DEDCD5] bg-white py-2 pl-9 pr-8 text-xs text-[#202A33] placeholder:text-[#6D747A] focus:border-[#226192] focus:outline-none"
                  />
                  {chunkSearch && (
                    <button
                      type="button"
                      onClick={() => {
                        setChunkSearch('')
                        setCurrentPage(1)
                      }}
                      aria-label="Clear chunk search"
                      className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-[#6D747A] hover:bg-[#EAE6DE]"
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>

                <div className="min-w-0 md:col-span-3">
                  <select
                    value={pageFilter}
                    onChange={(e) => {
                      setPageFilter(e.target.value)
                      setCurrentPage(1)
                    }}
                    aria-label="Filter chunks by page"
                    className="w-full min-w-0 max-w-full truncate rounded-md border border-[#DEDCD5] bg-white px-3 py-2 text-xs font-medium text-[#202A33] focus:border-[#226192] focus:outline-none"
                  >
                    <option value="all">All Pages</option>
                    {availablePages.map((p) => (
                      <option key={p} value={String(p)}>
                        Page {p}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="min-w-0 md:col-span-3">
                  <select
                    value={sectionFilter}
                    onChange={(e) => {
                      setSectionFilter(e.target.value)
                      setCurrentPage(1)
                    }}
                    aria-label="Filter chunks by section"
                    disabled={!showText || selectedMethod === 'all_methods'}
                    className="w-full min-w-0 max-w-full truncate rounded-md border border-[#DEDCD5] bg-white px-3 py-2 text-xs font-medium text-[#202A33] focus:border-[#226192] focus:outline-none disabled:opacity-50"
                  >
                    <option value="all">All Sections ({availableSections.length})</option>
                    {availableSections.map((sec) => (
                      <option key={sec} value={sec}>
                        {sec}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              {hasExplorerFilters && (
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[#6D747A]">
                  <span>
                    Filters applied — matching{' '}
                    <strong className="text-[#202A33]">{totalFilteredTextChunks}</strong> text
                    chunks
                    {showTables ? `, ${filteredTableChunks.length} tables` : ''}
                    {showImages ? `, ${filteredImageChunks.length} images` : ''}.
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      setChunkSearch('')
                      setPageFilter('all')
                      setSectionFilter('all')
                      setCurrentPage(1)
                    }}
                    className="font-semibold text-[#226192] hover:underline"
                  >
                    Reset Filters
                  </button>
                </div>
              )}
            </div>

            {/* Text Chunks / All-Methods Overview */}
            {showText && (
              <div className="space-y-4">
                {selectedMethod === 'all_methods' ? (
                  <div className="overflow-x-auto rounded-md border border-[#DEDCD5]">
                    <table className="min-w-full divide-y divide-[#DEDCD5] text-sm">
                      <thead className="bg-[#F8F7F4] text-left text-xs font-semibold uppercase text-[#6D747A]">
                        <tr>
                          <th className="px-4 py-3">Method</th>
                          <th className="px-4 py-3">Total Chunks</th>
                          <th className="px-4 py-3">Average Length</th>
                          <th className="px-4 py-3">Min Length</th>
                          <th className="px-4 py-3">Max Length</th>
                          <th className="px-4 py-3 text-right">Action</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#DEDCD5] bg-white">
                        {(summary?.method_stats ?? []).map((st) => (
                          <tr key={st.method} className="hover:bg-[#F8F7F4]/70">
                            <td className="px-4 py-3 font-semibold text-[#202A33]">{st.label}</td>
                            <td className="px-4 py-3 text-[#202A33]">{st.chunk_count}</td>
                            <td className="px-4 py-3 text-[#6D747A]">
                              {st.avg_chunk_length} chars
                            </td>
                            <td className="px-4 py-3 text-[#6D747A]">
                              {st.min_chunk_length} chars
                            </td>
                            <td className="px-4 py-3 text-[#6D747A]">
                              {st.max_chunk_length} chars
                            </td>
                            <td className="px-4 py-3 text-right">
                              <button
                                type="button"
                                onClick={() => {
                                  setSelectedMethod(st.method as ChunkMethodName)
                                  setCurrentPage(1)
                                }}
                                className="rounded-md bg-[#226192] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#1a4c73]"
                              >
                                View Chunks
                              </button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : isLoadingMethod ? (
                  <div className="flex items-center justify-center gap-2 rounded-md border border-[#DEDCD5] bg-[#F8F7F4] py-12 text-sm text-[#6D747A]">
                    <Loader2 className="h-5 w-5 animate-spin text-[#226192]" />
                    <span>Loading {activeMethodLabel} chunks...</span>
                  </div>
                ) : totalFilteredTextChunks === 0 ? (
                  <div className="rounded-md border border-[#DEDCD5] bg-[#F8F7F4] p-8 text-center text-sm text-[#6D747A]">
                    {allTextChunks.length === 0
                      ? `No text chunks generated for ${activeMethodLabel}.`
                      : `No ${activeMethodLabel} chunks match your active search or filters.`}
                  </div>
                ) : (
                  <>
                    {/* Pagination Bar */}
                    <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-[#DEDCD5] bg-[#F8F7F4] px-4 py-3 text-xs">
                      <span className="text-[#6D747A]">
                        Showing <strong className="text-[#202A33]">{startIdx + 1}</strong>–
                        <strong className="text-[#202A33]">
                          {Math.min(startIdx + PAGE_SIZE, totalFilteredTextChunks)}
                        </strong>{' '}
                        of <strong className="text-[#202A33]">{totalFilteredTextChunks}</strong>{' '}
                        {activeMethodLabel} chunks
                      </span>

                      <div className="flex flex-wrap items-center gap-1.5">
                        <button
                          type="button"
                          disabled={safePage <= 1}
                          onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
                          className="rounded-md border border-[#DEDCD5] bg-white px-2.5 py-1 text-xs font-semibold text-[#202A33] hover:border-[#226192] disabled:opacity-40"
                        >
                          Previous
                        </button>
                        {Array.from({ length: totalPages }, (_, idx) => idx + 1).map((pageNum) => (
                          <button
                            key={pageNum}
                            type="button"
                            onClick={() => setCurrentPage(pageNum)}
                            className={`rounded-md px-2.5 py-1 text-xs font-semibold ${
                              pageNum === safePage
                                ? 'bg-[#226192] text-white'
                                : 'border border-[#DEDCD5] bg-white text-[#202A33] hover:border-[#226192]'
                            }`}
                          >
                            {pageNum}
                          </button>
                        ))}
                        <button
                          type="button"
                          disabled={safePage >= totalPages}
                          onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
                          className="rounded-md border border-[#DEDCD5] bg-white px-2.5 py-1 text-xs font-semibold text-[#202A33] hover:border-[#226192] disabled:opacity-40"
                        >
                          Next
                        </button>
                      </div>
                    </div>

                    {/* Chunk Cards */}
                    <div className="space-y-3">
                      {paginatedChunks.map((chunk, idx) => {
                        const globalIdx = startIdx + idx
                        const prevChunk =
                          globalIdx > 0 ? filteredTextChunks[globalIdx - 1] : undefined
                        return (
                          <TextChunkCard
                            key={chunk.chunk_id}
                            chunk={chunk}
                            methodLabel={activeMethodLabel}
                            previousChunk={prevChunk}
                            onInspect={setInspectedChunk}
                          />
                        )
                      })}
                    </div>
                  </>
                )}
              </div>
            )}

            {showTables && (
              <div className="space-y-3 border-t border-[#DEDCD5] pt-5">
                <h3 className="font-display text-lg font-semibold text-[#202A33]">
                  Table Chunks ({filteredTableChunks.length})
                </h3>
                <TableChunksView tables={filteredTableChunks} />
              </div>
            )}

            {showImages && (
              <div className="space-y-3 border-t border-[#DEDCD5] pt-5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="font-display text-lg font-semibold text-[#202A33]">
                    Content Image Chunks ({filteredImageChunks.length})
                  </h3>
                  <span className="text-xs text-[#6D747A]">
                    Decorative header/footer logos are excluded
                  </span>
                </div>
                <ImageChunksView images={filteredImageChunks} />
              </div>
            )}
          </section>
        </>
      )}

      <ChunkInspectorModal
        chunk={inspectedChunk}
        methodLabel={activeMethodLabel}
        relatedTables={tableData?.tables ?? []}
        relatedImages={imageData?.images ?? []}
        onClose={() => setInspectedChunk(null)}
      />
    </div>
  )
}
