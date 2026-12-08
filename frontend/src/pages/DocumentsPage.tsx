import React, { useMemo, useState } from 'react'
import {
  AlertTriangle,
  ArrowRight,
  Calendar,
  CheckCircle2,
  Eye,
  FileText,
  FileUp,
  HardDrive,
  Layers,
  LayoutGrid,
  List,
  Loader2,
  Search,
  X,
} from 'lucide-react'
import type { DocumentSummary } from '../types/document'

interface DocumentsPageProps {
  documents: DocumentSummary[]
  activeDocumentId: string | null
  isUploading?: boolean
  onOpenViewer: (documentId: string) => void
  onOpenWorkspace: (documentId: string) => void
  onUploadDocument: () => void
}

type StatusFilter = 'all' | 'ready' | 'warnings'
type SortOption = 'newest' | 'oldest' | 'name_asc' | 'name_desc'
type ViewMode = 'grid' | 'list'

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function formatDate(iso?: string): string {
  if (!iso) return '—'
  const parsed = new Date(iso)
  if (Number.isNaN(parsed.getTime())) return '—'
  return parsed.toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  })
}

export const DocumentsPage: React.FC<DocumentsPageProps> = ({
  documents,
  activeDocumentId,
  isUploading = false,
  onOpenViewer,
  onOpenWorkspace,
  onUploadDocument,
}) => {
  const [searchQuery, setSearchQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all')
  const [sortBy, setSortBy] = useState<SortOption>('newest')
  const [viewMode, setViewMode] = useState<ViewMode>('grid')

  const counts = useMemo(() => {
    const readyCount = documents.filter((d) => d.status === 'completed').length
    const warningsCount = documents.filter((d) => d.status === 'completed_with_warnings').length
    return { total: documents.length, ready: readyCount, warnings: warningsCount }
  }, [documents])

  const filteredAndSorted = useMemo(() => {
    const q = searchQuery.trim().toLowerCase()
    const filtered = documents.filter((doc) => {
      if (statusFilter === 'ready' && doc.status !== 'completed') return false
      if (statusFilter === 'warnings' && doc.status !== 'completed_with_warnings') return false
      if (q && !doc.document.toLowerCase().includes(q)) return false
      return true
    })

    const sorted = [...filtered]
    sorted.sort((a, b) => {
      if (sortBy === 'name_asc') return a.document.localeCompare(b.document)
      if (sortBy === 'name_desc') return b.document.localeCompare(a.document)
      const timeA = a.created_at ? new Date(a.created_at).getTime() : 0
      const timeB = b.created_at ? new Date(b.created_at).getTime() : 0
      return sortBy === 'oldest' ? timeA - timeB : timeB - timeA
    })
    return sorted
  }, [documents, searchQuery, statusFilter, sortBy])

  const hasSearch = searchQuery.trim().length > 0
  const hasFilter = statusFilter !== 'all'

  return (
    <div className="space-y-6">
      {/* Header */}
      <header className="flex flex-col gap-4 border-b border-[#DEDCD5] pb-6 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#226192]">
            Document Library
          </p>
          <h1 className="mt-1 font-display text-3xl font-semibold text-[#202A33] sm:text-4xl">
            My Documents
          </h1>
          <p className="mt-1.5 text-sm text-[#6D747A] sm:text-base">
            Your documents, organized and ready to explore.
          </p>
        </div>

        <button
          type="button"
          onClick={onUploadDocument}
          className="inline-flex min-h-[44px] items-center justify-center gap-2 self-start rounded-md bg-[#226192] px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-[#1a4c73] sm:self-auto"
        >
          <FileUp className="h-4 w-4" />
          Upload Document
        </button>
      </header>

      {/* Active Upload Notice if currently processing */}
      {isUploading && (
        <div className="flex items-center gap-2.5 rounded-md border border-[#EF8557] bg-[#EF8557]/10 px-4 py-3 text-xs font-medium text-[#202A33]">
          <Loader2 className="h-4 w-4 animate-spin text-[#EF8557]" />
          <span>A new PDF upload is currently processing in your Workspace...</span>
        </div>
      )}

      {/* Search, Filters, Sorting, and Grid/List Toggle */}
      {documents.length > 0 && (
        <div className="flex flex-col gap-4 rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] p-4">
          <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
            {/* Search Input */}
            <div className="relative flex-1 lg:max-w-md">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#6D747A]" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search documents by filename..."
                aria-label="Search documents by filename"
                className="w-full rounded-md border border-[#DEDCD5] bg-white py-2.5 pl-9 pr-9 text-sm text-[#202A33] placeholder:text-[#6D747A] focus:border-[#226192] focus:outline-none"
              />
              {hasSearch && (
                <button
                  type="button"
                  onClick={() => setSearchQuery('')}
                  aria-label="Clear search"
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-1 text-[#6D747A] hover:bg-[#EAE6DE] hover:text-[#202A33]"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              )}
            </div>

            {/* Sort + Grid/List Controls */}
            <div className="flex flex-wrap items-center gap-2.5">
              <div className="flex items-center gap-2">
                <label
                  htmlFor="documents-sort"
                  className="text-xs font-semibold uppercase tracking-wide text-[#6D747A]"
                >
                  Sort:
                </label>
                <select
                  id="documents-sort"
                  value={sortBy}
                  onChange={(e) => setSortBy(e.target.value as SortOption)}
                  className="rounded-md border border-[#DEDCD5] bg-white px-3 py-2 text-xs font-semibold text-[#202A33] focus:border-[#226192] focus:outline-none"
                >
                  <option value="newest">Recently uploaded</option>
                  <option value="oldest">Oldest first</option>
                  <option value="name_asc">Name A–Z</option>
                  <option value="name_desc">Name Z–A</option>
                </select>
              </div>

              <div
                role="group"
                aria-label="Document layout view"
                className="inline-flex rounded-md border border-[#DEDCD5] bg-white p-0.5"
              >
                <button
                  type="button"
                  onClick={() => setViewMode('grid')}
                  aria-label="Grid view"
                  aria-pressed={viewMode === 'grid'}
                  className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1.5 text-xs font-medium transition ${
                    viewMode === 'grid'
                      ? 'bg-[#226192] text-white'
                      : 'text-[#6D747A] hover:text-[#202A33]'
                  }`}
                >
                  <LayoutGrid className="h-3.5 w-3.5" />
                  Grid
                </button>
                <button
                  type="button"
                  onClick={() => setViewMode('list')}
                  aria-label="List view"
                  aria-pressed={viewMode === 'list'}
                  className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1.5 text-xs font-medium transition ${
                    viewMode === 'list'
                      ? 'bg-[#226192] text-white'
                      : 'text-[#6D747A] hover:text-[#202A33]'
                  }`}
                >
                  <List className="h-3.5 w-3.5" />
                  List
                </button>
              </div>
            </div>
          </div>

          {/* Processing Status Filters */}
          <div className="flex flex-wrap items-center gap-2 border-t border-[#DEDCD5] pt-3">
            <span className="text-xs font-semibold uppercase tracking-wide text-[#6D747A]">
              Status:
            </span>
            {(
              [
                { id: 'all', label: `All Documents (${counts.total})` },
                { id: 'ready', label: `Ready (${counts.ready})` },
                ...(counts.warnings > 0
                  ? [{ id: 'warnings', label: `Warnings (${counts.warnings})` }]
                  : []),
              ] as { id: StatusFilter; label: string }[]
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setStatusFilter(tab.id)}
                className={`rounded-md px-3 py-1.5 text-xs font-semibold transition ${
                  statusFilter === tab.id
                    ? 'bg-[#226192] text-white'
                    : 'border border-[#DEDCD5] bg-white text-[#202A33] hover:border-[#226192]'
                }`}
              >
                {tab.label}
              </button>
            ))}

            <span className="ml-auto text-xs text-[#6D747A]">
              Showing {filteredAndSorted.length} of {documents.length}
            </span>
          </div>
        </div>
      )}

      {/* Empty States */}
      {documents.length === 0 ? (
        <div className="flex flex-col items-center justify-center rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] px-6 py-16 text-center">
          <span className="inline-flex h-12 w-12 items-center justify-center rounded-md border border-[#DEDCD5] bg-white text-[#226192]">
            <FileUp className="h-6 w-6" />
          </span>
          <h2 className="mt-4 font-display text-2xl font-semibold text-[#202A33]">
            No uploaded documents yet
          </h2>
          <p className="mt-2 max-w-md text-sm text-[#6D747A]">
            Upload your first PDF to build your searchable document library and open original PDFs alongside AI analysis.
          </p>
          <button
            type="button"
            onClick={onUploadDocument}
            className="mt-6 inline-flex items-center gap-2 rounded-md bg-[#226192] px-5 py-2.5 text-sm font-semibold text-white hover:bg-[#1a4c73]"
          >
            <FileUp className="h-4 w-4" />
            Upload Document
          </button>
        </div>
      ) : filteredAndSorted.length === 0 ? (
        <div className="flex flex-col items-center justify-center rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] px-6 py-14 text-center">
          <Search className="h-8 w-8 text-[#6D747A]" />
          <h2 className="mt-4 font-display text-xl font-semibold text-[#202A33]">
            {hasSearch
              ? `No documents match "${searchQuery.trim()}"`
              : 'No documents match the selected status filter'}
          </h2>
          <p className="mt-2 max-w-md text-sm text-[#6D747A]">
            {hasSearch
              ? 'Try checking your spelling or clear your search query to view all documents.'
              : 'Reset your status filter to browse all uploaded documents.'}
          </p>
          <div className="mt-5 flex flex-wrap justify-center gap-2.5">
            {hasSearch && (
              <button
                type="button"
                onClick={() => setSearchQuery('')}
                className="inline-flex items-center gap-1.5 rounded-md bg-[#226192] px-4 py-2 text-xs font-semibold text-white hover:bg-[#1a4c73]"
              >
                Clear Search
              </button>
            )}
            {hasFilter && (
              <button
                type="button"
                onClick={() => setStatusFilter('all')}
                className="inline-flex items-center gap-1.5 rounded-md border border-[#DEDCD5] bg-white px-4 py-2 text-xs font-semibold text-[#202A33] hover:border-[#226192]"
              >
                Show All Documents
              </button>
            )}
          </div>
        </div>
      ) : viewMode === 'grid' ? (
        /* Grid Display */
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {filteredAndSorted.map((doc) => {
            const isActive = doc.document_id === activeDocumentId
            const isWarning = doc.status === 'completed_with_warnings'

            return (
              <article
                key={doc.document_id}
                className={`flex flex-col justify-between rounded-lg border p-5 transition ${
                  isActive
                    ? 'border-[#226192] bg-white'
                    : 'border-[#DEDCD5] bg-white hover:border-[#226192]'
                }`}
              >
                <div>
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-md border border-[#DEDCD5] bg-[#F8F7F4] text-[#226192]">
                      <FileText className="h-5 w-5" />
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5">
                      {isActive && (
                        <span className="rounded bg-[#EF8557]/15 px-2 py-0.5 text-[11px] font-semibold text-[#b5532a]">
                          Selected
                        </span>
                      )}
                      <span
                        className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-[11px] font-semibold ${
                          isWarning
                            ? 'bg-[#EF8557]/15 text-[#b5532a]'
                            : 'bg-[#226192]/10 text-[#226192]'
                        }`}
                      >
                        {isWarning ? (
                          <AlertTriangle className="h-3 w-3" />
                        ) : (
                          <CheckCircle2 className="h-3 w-3" />
                        )}
                        {isWarning ? 'Warnings' : 'Ready'}
                      </span>
                    </div>
                  </div>

                  <h2 className="mt-4 line-clamp-2 font-sans text-base font-semibold text-[#202A33]">
                    {doc.document}
                  </h2>

                  <dl className="mt-4 grid grid-cols-2 gap-y-2 text-xs text-[#6D747A]">
                    <div className="inline-flex items-center gap-1.5">
                      <Layers className="h-3.5 w-3.5 text-[#226192]" />
                      <span>
                        {doc.total_pages} {doc.total_pages === 1 ? 'page' : 'pages'}
                      </span>
                    </div>
                    <div className="inline-flex items-center gap-1.5">
                      <HardDrive className="h-3.5 w-3.5 text-[#6D747A]" />
                      <span>{formatBytes(doc.file_size_bytes)}</span>
                    </div>
                    <div className="col-span-2 inline-flex items-center gap-1.5">
                      <Calendar className="h-3.5 w-3.5 text-[#6D747A]" />
                      <span>Uploaded {formatDate(doc.created_at)}</span>
                    </div>
                  </dl>
                </div>

                <div className="mt-5 flex items-center gap-2 border-t border-[#DEDCD5] pt-4">
                  <button
                    type="button"
                    onClick={() => onOpenViewer(doc.document_id)}
                    className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-md bg-[#226192] px-3 py-2 text-xs font-semibold text-white transition hover:bg-[#1a4c73]"
                  >
                    <Eye className="h-3.5 w-3.5" />
                    Open Document
                  </button>
                  <button
                    type="button"
                    onClick={() => onOpenWorkspace(doc.document_id)}
                    className="inline-flex items-center justify-center gap-1 rounded-md border border-[#DEDCD5] bg-[#F8F7F4] px-3 py-2 text-xs font-semibold text-[#202A33] transition hover:border-[#226192] hover:bg-white"
                  >
                    Workspace
                    <ArrowRight className="h-3.5 w-3.5" />
                  </button>
                </div>
              </article>
            )
          })}
        </div>
      ) : (
        /* List Display */
        <div className="overflow-x-auto rounded-lg border border-[#DEDCD5] bg-white">
          <table className="min-w-full divide-y divide-[#DEDCD5] text-sm">
            <thead className="bg-[#F8F7F4] text-left text-xs font-semibold uppercase tracking-wide text-[#6D747A]">
              <tr>
                <th className="px-4 py-3">Document</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Pages</th>
                <th className="px-4 py-3">Size</th>
                <th className="px-4 py-3">Uploaded</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#DEDCD5] bg-white">
              {filteredAndSorted.map((doc) => {
                const isActive = doc.document_id === activeDocumentId
                const isWarning = doc.status === 'completed_with_warnings'
                return (
                  <tr
                    key={doc.document_id}
                    className="transition hover:bg-[#F8F7F4]/70"
                  >
                    <td className="px-4 py-3.5">
                      <div className="flex items-center gap-3">
                        <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded border border-[#DEDCD5] bg-[#F8F7F4] text-[#226192]">
                          <FileText className="h-4 w-4" />
                        </span>
                        <div className="min-w-0">
                          <p className="max-w-xs truncate font-semibold text-[#202A33] sm:max-w-sm">
                            {doc.document}
                          </p>
                          {isActive && (
                            <span className="text-[11px] font-semibold text-[#EF8557]">
                              Currently selected
                            </span>
                          )}
                        </div>
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-4 py-3.5">
                      <span
                        className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-xs font-semibold ${
                          isWarning
                            ? 'bg-[#EF8557]/15 text-[#b5532a]'
                            : 'bg-[#226192]/10 text-[#226192]'
                        }`}
                      >
                        {isWarning ? 'Warnings' : 'Ready'}
                      </span>
                    </td>
                    <td className="whitespace-nowrap px-4 py-3.5 text-xs text-[#202A33]">
                      {doc.total_pages} pages
                    </td>
                    <td className="whitespace-nowrap px-4 py-3.5 text-xs text-[#6D747A]">
                      {formatBytes(doc.file_size_bytes)}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3.5 text-xs text-[#6D747A]">
                      {formatDate(doc.created_at)}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3.5 text-right">
                      <div className="inline-flex items-center justify-end gap-2">
                        <button
                          type="button"
                          onClick={() => onOpenViewer(doc.document_id)}
                          className="inline-flex items-center gap-1.5 rounded-md bg-[#226192] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#1a4c73]"
                        >
                          <Eye className="h-3.5 w-3.5" />
                          Open Document
                        </button>
                        <button
                          type="button"
                          onClick={() => onOpenWorkspace(doc.document_id)}
                          className="inline-flex items-center gap-1 rounded-md border border-[#DEDCD5] bg-[#F8F7F4] px-2.5 py-1.5 text-xs font-semibold text-[#202A33] hover:border-[#226192]"
                        >
                          Workspace
                        </button>
                      </div>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
