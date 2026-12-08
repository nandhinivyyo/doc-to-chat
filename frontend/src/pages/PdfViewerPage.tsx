import React, { useEffect, useRef, useState } from 'react'
import * as pdfjsLib from 'pdfjs-dist'
import type { PDFDocumentProxy, RenderTask } from 'pdfjs-dist'
import pdfWorkerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import {
  AlertCircle,
  ArrowLeft,
  Calendar,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  FileText,
  GitCompare,
  HardDrive,
  Image as ImageIcon,
  Layers,
  Loader2,
  Maximize2,
  MessageSquare,
  Minimize2,
  Table2,
  ZoomIn,
  ZoomOut,
} from 'lucide-react'
import { resolvePdfUrl } from '../services/api'
import type {
  ClassifiedDocumentResponse,
  DocumentExtractionResponse,
  DocumentSummary,
} from '../types/document'

pdfjsLib.GlobalWorkerOptions.workerSrc = pdfWorkerUrl

interface PdfViewerPageProps {
  documentId: string
  documents: DocumentSummary[]
  summary: DocumentSummary | null
  extraction: DocumentExtractionResponse | null
  classification: ClassifiedDocumentResponse | null
  onBackToDocuments: () => void
  onSwitchDocument: (documentId: string) => void
  onAskAi: () => void
  onExploreChunks: () => void
  onCompareMethods: () => void
  onViewTablesAndImages: () => void
  initialPage?: number
}

type ZoomMode = 'fit-width' | 'fit-page' | 'custom'

function formatBytes(bytes?: number): string {
  if (bytes === undefined || bytes === null) return '—'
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

export const PdfViewerPage: React.FC<PdfViewerPageProps> = ({
  documentId,
  documents,
  summary,
  extraction,
  classification,
  onBackToDocuments,
  onSwitchDocument,
  onAskAi,
  onExploreChunks,
  onCompareMethods,
  onViewTablesAndImages,
  initialPage = 1,
}) => {
  const viewerShellRef = useRef<HTMLDivElement | null>(null)
  const previewContainerRef = useRef<HTMLDivElement | null>(null)
  const canvasRef = useRef<HTMLCanvasElement | null>(null)

  const [pdfDoc, setPdfDoc] = useState<PDFDocumentProxy | null>(null)
  const [totalPages, setTotalPages] = useState<number>(summary?.total_pages ?? 1)
  const [currentPage, setCurrentPage] = useState<number>(1)
  const [pageInput, setPageInput] = useState<string>('1')

  const [zoomMode, setZoomMode] = useState<ZoomMode>('fit-width')
  const [customScale, setCustomScale] = useState<number>(1.0)
  const [displayScale, setDisplayScale] = useState<number>(1.0)
  const [containerSize, setContainerSize] = useState<{ width: number; height: number }>({
    width: 820,
    height: 700,
  })

  const [isLoadingPdf, setIsLoadingPdf] = useState<boolean>(true)
  const [isRenderingPage, setIsRenderingPage] = useState<boolean>(false)
  const [pdfError, setPdfError] = useState<string | null>(null)
  const [isFullscreen, setIsFullscreen] = useState<boolean>(false)

  // Observe container dimensions for responsive fit-width / fit-page calculations
  useEffect(() => {
    const el = previewContainerRef.current
    if (!el) return

    const updateSize = () => {
      setContainerSize({
        width: el.clientWidth,
        height: el.clientHeight,
      })
    }
    updateSize()

    if (typeof ResizeObserver === 'undefined') {
      window.addEventListener('resize', updateSize)
      return () => window.removeEventListener('resize', updateSize)
    }

    const observer = new ResizeObserver(updateSize)
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  // Track Fullscreen API state cleanly
  useEffect(() => {
    const onFsChange = () => {
      setIsFullscreen(Boolean(document.fullscreenElement))
    }
    document.addEventListener('fullscreenchange', onFsChange)
    return () => document.removeEventListener('fullscreenchange', onFsChange)
  }, [])

  useEffect(() => {
    if (!pdfDoc && summary?.total_pages) {
      setTotalPages(summary.total_pages)
    }
  }, [pdfDoc, summary?.total_pages])

  // Load actual original PDF binary cleanly whenever documentId changes
  useEffect(() => {
    let cancelled = false
    let activeDoc: PDFDocumentProxy | null = null
    const requestedPage = Math.max(1, Math.floor(initialPage || 1))

    setPdfDoc(null)
    setCurrentPage(requestedPage)
    setPageInput(String(requestedPage))
    setIsLoadingPdf(true)
    setPdfError(null)

    const url = resolvePdfUrl(documentId)
    const loadingTask = pdfjsLib.getDocument({ url })

    void loadingTask.promise
      .then((loaded) => {
        if (cancelled) {
          return
        }
        activeDoc = loaded
        const clamped = Math.max(1, Math.min(requestedPage, loaded.numPages))
        setPdfDoc(loaded)
        setTotalPages(loaded.numPages)
        setCurrentPage(clamped)
        setPageInput(String(clamped))
        setIsLoadingPdf(false)
      })
      .catch((err: unknown) => {
        if (cancelled) return
        const msg =
          err instanceof Error && err.message
            ? err.message
            : 'Unable to load the original PDF file for preview.'
        setPdfError(
          msg.includes('404') || msg.toLowerCase().includes('missing')
            ? 'The original uploaded PDF binary is unavailable on disk for this older document, though its extracted content remains available.'
            : msg,
        )
        setIsLoadingPdf(false)
      })

    return () => {
      cancelled = true
      void loadingTask.destroy()
      if (activeDoc) {
        void activeDoc.cleanup()
      }
    }
  }, [documentId])

  // Render active page onto high-DPI canvas
  useEffect(() => {
    if (!pdfDoc) return
    let cancelled = false
    let renderTask: RenderTask | null = null

    const safePage = Math.max(1, Math.min(currentPage, pdfDoc.numPages))
    setIsRenderingPage(true)

    void pdfDoc
      .getPage(safePage)
      .then((page) => {
        if (cancelled) return
        const canvas = canvasRef.current
        if (!canvas) return
        const ctx = canvas.getContext('2d')
        if (!ctx) return

        const baseViewport = page.getViewport({ scale: 1 })
        let nextScale = customScale
        if (zoomMode === 'fit-width') {
          const availW = Math.max(260, containerSize.width - 40)
          nextScale = availW / baseViewport.width
        } else if (zoomMode === 'fit-page') {
          const availW = Math.max(260, containerSize.width - 40)
          const availH = Math.max(360, containerSize.height - 40)
          nextScale = Math.min(availW / baseViewport.width, availH / baseViewport.height)
        }
        nextScale = Math.max(0.35, Math.min(3.0, nextScale))
        setDisplayScale(nextScale)

        const dpr = Math.min(window.devicePixelRatio || 1, 2)
        const viewport = page.getViewport({ scale: nextScale * dpr })

        canvas.width = Math.floor(viewport.width)
        canvas.height = Math.floor(viewport.height)
        canvas.style.width = `${Math.floor(viewport.width / dpr)}px`
        canvas.style.height = `${Math.floor(viewport.height / dpr)}px`

        renderTask = page.render({
          canvas,
          canvasContext: ctx,
          viewport,
        })
        return renderTask.promise
      })
      .then(() => {
        if (!cancelled) setIsRenderingPage(false)
      })
      .catch((err: unknown) => {
        if (cancelled) return
        if (
          err &&
          typeof err === 'object' &&
          'name' in err &&
          (err as { name: string }).name === 'RenderingCancelledException'
        ) {
          return
        }
        setPdfError('Failed to render this PDF page.')
        setIsRenderingPage(false)
      })

    return () => {
      cancelled = true
      if (renderTask) {
        renderTask.cancel()
      }
    }
  }, [pdfDoc, currentPage, zoomMode, customScale, containerSize])

  const goToPage = (target: number) => {
    const bounded = Math.max(1, Math.min(target, totalPages))
    setCurrentPage(bounded)
    setPageInput(String(bounded))
  }

  const handlePageInputSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    const parsed = Number.parseInt(pageInput, 10)
    if (!Number.isNaN(parsed)) {
      goToPage(parsed)
    } else {
      setPageInput(String(currentPage))
    }
  }

  const adjustZoom = (delta: number) => {
    const base = zoomMode === 'custom' ? customScale : displayScale
    const next = Math.max(0.5, Math.min(2.5, Math.round((base + delta) * 20) / 20))
    setZoomMode('custom')
    setCustomScale(next)
  }

  const toggleFullscreen = () => {
    const target = viewerShellRef.current
    if (!target) return
    if (document.fullscreenElement) {
      void document.exitFullscreen().catch(() => {})
    } else {
      void target.requestFullscreen?.().catch(() => {})
    }
  }

  const docTitle = summary?.document ?? documentId
  const isWarning = summary?.status === 'completed_with_warnings'

  return (
    <div ref={viewerShellRef} className="space-y-5">
      {/* Top Toolbar */}
      <div className="flex flex-col gap-3 rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] p-4 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex min-w-0 flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={onBackToDocuments}
            className="inline-flex items-center gap-1.5 rounded-md border border-[#DEDCD5] bg-white px-3 py-2 text-xs font-semibold text-[#202A33] transition hover:border-[#226192] hover:text-[#226192]"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Documents
          </button>

          <div className="min-w-0">
            <h1 className="max-w-xs truncate font-display text-lg font-semibold text-[#202A33] sm:max-w-md">
              {docTitle}
            </h1>
          </div>

          {documents.length > 1 && (
            <select
              value={documentId}
              onChange={(e) => {
                if (e.target.value) onSwitchDocument(e.target.value)
              }}
              aria-label="Switch PDF document in viewer"
              className="max-w-[200px] rounded-md border border-[#DEDCD5] bg-white px-2.5 py-1.5 text-xs font-medium text-[#202A33] focus:border-[#226192] focus:outline-none"
            >
              {documents.map((doc) => (
                <option key={doc.document_id} value={doc.document_id}>
                  {doc.document} ({doc.total_pages}p)
                </option>
              ))}
            </select>
          )}
        </div>

        {/* Page Navigation, Zoom & Fullscreen Controls */}
        <div className="flex flex-wrap items-center gap-2">
          {/* Page Controls */}
          <div className="inline-flex items-center gap-1 rounded-md border border-[#DEDCD5] bg-white px-1.5 py-1">
            <button
              type="button"
              disabled={currentPage <= 1 || !pdfDoc}
              onClick={() => goToPage(currentPage - 1)}
              aria-label="Previous page"
              className="rounded p-1 text-[#202A33] hover:bg-[#F8F7F4] disabled:opacity-40"
            >
              <ChevronLeft className="h-4 w-4" />
            </button>

            <form onSubmit={handlePageInputSubmit} className="inline-flex items-center gap-1 text-xs">
              <input
                type="text"
                inputMode="numeric"
                value={pageInput}
                onChange={(e) => setPageInput(e.target.value)}
                onBlur={() => goToPage(Number.parseInt(pageInput, 10) || currentPage)}
                aria-label="Current page number"
                className="w-9 rounded border border-[#DEDCD5] bg-[#F8F7F4] py-0.5 text-center font-semibold text-[#202A33] focus:border-[#226192] focus:outline-none"
              />
              <span className="pr-1 font-medium text-[#6D747A]">/ {totalPages}</span>
            </form>

            <button
              type="button"
              disabled={currentPage >= totalPages || !pdfDoc}
              onClick={() => goToPage(currentPage + 1)}
              aria-label="Next page"
              className="rounded p-1 text-[#202A33] hover:bg-[#F8F7F4] disabled:opacity-40"
            >
              <ChevronRight className="h-4 w-4" />
            </button>
          </div>

          {/* Zoom Controls */}
          <div className="inline-flex items-center gap-1 rounded-md border border-[#DEDCD5] bg-white px-1.5 py-1">
            <button
              type="button"
              disabled={!pdfDoc}
              onClick={() => adjustZoom(-0.2)}
              aria-label="Zoom out"
              className="rounded p-1 text-[#202A33] hover:bg-[#F8F7F4] disabled:opacity-40"
            >
              <ZoomOut className="h-4 w-4" />
            </button>
            <span className="min-w-[44px] text-center text-xs font-semibold text-[#202A33]">
              {Math.round(displayScale * 100)}%
            </span>
            <button
              type="button"
              disabled={!pdfDoc}
              onClick={() => adjustZoom(0.2)}
              aria-label="Zoom in"
              className="rounded p-1 text-[#202A33] hover:bg-[#F8F7F4] disabled:opacity-40"
            >
              <ZoomIn className="h-4 w-4" />
            </button>
          </div>

          <button
            type="button"
            onClick={() => setZoomMode('fit-width')}
            className={`rounded-md px-2.5 py-1.5 text-xs font-semibold transition ${
              zoomMode === 'fit-width'
                ? 'bg-[#226192] text-white'
                : 'border border-[#DEDCD5] bg-white text-[#202A33] hover:border-[#226192]'
            }`}
          >
            Fit Width
          </button>

          <button
            type="button"
            onClick={() => setZoomMode('fit-page')}
            className={`rounded-md px-2.5 py-1.5 text-xs font-semibold transition ${
              zoomMode === 'fit-page'
                ? 'bg-[#226192] text-white'
                : 'border border-[#DEDCD5] bg-white text-[#202A33] hover:border-[#226192]'
            }`}
          >
            Fit Page
          </button>

          <button
            type="button"
            onClick={toggleFullscreen}
            aria-label={isFullscreen ? 'Exit fullscreen' : 'Enter fullscreen'}
            className="inline-flex items-center gap-1 rounded-md border border-[#DEDCD5] bg-white px-2.5 py-1.5 text-xs font-semibold text-[#202A33] hover:border-[#226192]"
          >
            {isFullscreen ? (
              <Minimize2 className="h-3.5 w-3.5" />
            ) : (
              <Maximize2 className="h-3.5 w-3.5" />
            )}
          </button>
        </div>
      </div>

      {/* Main Preview + Document Information Panel */}
      <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-12">
        {/* PDF Canvas Preview Area */}
        <div
          ref={previewContainerRef}
          aria-label="PDF Page Preview"
          className="flex min-h-[540px] max-h-[82vh] flex-col items-center overflow-auto rounded-lg border border-[#DEDCD5] bg-[#DFDBD2] p-5 lg:col-span-8"
        >
          {isLoadingPdf ? (
            <div className="my-auto flex flex-col items-center gap-3 text-sm text-[#202A33]">
              <Loader2 className="h-7 w-7 animate-spin text-[#226192]" />
              <span className="font-medium">Loading original PDF document...</span>
            </div>
          ) : pdfError ? (
            <div className="my-auto max-w-md rounded-lg border border-[#DEDCD5] bg-white p-6 text-center">
              <AlertCircle className="mx-auto h-8 w-8 text-[#EF8557]" />
              <h2 className="mt-3 font-display text-lg font-semibold text-[#202A33]">
                PDF Preview Unavailable
              </h2>
              <p className="mt-2 text-xs leading-relaxed text-[#6D747A]">{pdfError}</p>
              <button
                type="button"
                onClick={onViewTablesAndImages}
                className="mt-4 inline-flex items-center gap-1.5 rounded-md bg-[#226192] px-4 py-2 text-xs font-semibold text-white hover:bg-[#1a4c73]"
              >
                Inspect Extracted Content
              </button>
            </div>
          ) : (
            <div className="relative flex flex-col items-center">
              <canvas
                ref={canvasRef}
                aria-label={`Rendered page ${currentPage} of ${docTitle}`}
                className="rounded border border-[#DEDCD5] bg-white"
              />
              {isRenderingPage && (
                <div className="mt-2 inline-flex items-center gap-1.5 rounded bg-white/90 px-2.5 py-1 text-[11px] font-medium text-[#6D747A]">
                  <Loader2 className="h-3 w-3 animate-spin text-[#226192]" />
                  Rendering page {currentPage}...
                </div>
              )}
            </div>
          )}
        </div>

        {/* Right Side Panel: Metadata & Quick Actions */}
        <aside className="space-y-5 lg:col-span-4">
          <div className="rounded-lg border border-[#DEDCD5] bg-white p-5">
            <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#226192]">
              Document Details
            </p>
            <h2 className="mt-1 font-display text-lg font-semibold text-[#202A33]">
              Document Information
            </h2>

            <dl className="mt-4 divide-y divide-[#DEDCD5] text-xs">
              <div className="flex items-start justify-between gap-3 py-2.5">
                <dt className="inline-flex shrink-0 items-center gap-1.5 text-[#6D747A]">
                  <FileText className="h-3.5 w-3.5 text-[#226192]" />
                  Filename
                </dt>
                <dd className="break-all text-right font-semibold text-[#202A33]">{docTitle}</dd>
              </div>

              <div className="flex items-center justify-between gap-3 py-2.5">
                <dt className="inline-flex items-center gap-1.5 text-[#6D747A]">
                  <Layers className="h-3.5 w-3.5 text-[#226192]" />
                  Page Count
                </dt>
                <dd className="font-semibold text-[#202A33]">
                  {summary?.total_pages ?? totalPages} pages
                </dd>
              </div>

              <div className="flex items-center justify-between gap-3 py-2.5">
                <dt className="inline-flex items-center gap-1.5 text-[#6D747A]">
                  <HardDrive className="h-3.5 w-3.5 text-[#6D747A]" />
                  File Size
                </dt>
                <dd className="font-semibold text-[#202A33]">
                  {formatBytes(summary?.file_size_bytes)}
                </dd>
              </div>

              <div className="flex items-center justify-between gap-3 py-2.5">
                <dt className="inline-flex items-center gap-1.5 text-[#6D747A]">
                  <Calendar className="h-3.5 w-3.5 text-[#6D747A]" />
                  Upload Date
                </dt>
                <dd className="font-semibold text-[#202A33]">{formatDate(summary?.created_at)}</dd>
              </div>

              <div className="flex items-center justify-between gap-3 py-2.5">
                <dt className="text-[#6D747A]">Extraction Status</dt>
                <dd>
                  <span
                    className={`inline-flex items-center gap-1 rounded px-2 py-0.5 font-semibold ${
                      isWarning
                        ? 'bg-[#EF8557]/15 text-[#b5532a]'
                        : 'bg-[#226192]/10 text-[#226192]'
                    }`}
                  >
                    <CheckCircle2 className="h-3 w-3" />
                    {summary ? (isWarning ? 'Warnings' : 'Ready') : 'Loading'}
                  </span>
                </dd>
              </div>

              <div className="flex items-center justify-between gap-3 py-2.5">
                <dt className="inline-flex items-center gap-1.5 text-[#6D747A]">
                  <Table2 className="h-3.5 w-3.5 text-[#226192]" />
                  Extracted Tables
                </dt>
                <dd className="font-semibold text-[#202A33]">
                  {extraction?.summary.tables ?? summary?.tables ?? '—'}
                </dd>
              </div>

              <div className="flex items-center justify-between gap-3 py-2.5">
                <dt className="inline-flex items-center gap-1.5 text-[#6D747A]">
                  <ImageIcon className="h-3.5 w-3.5 text-[#EF8557]" />
                  Extracted Images
                </dt>
                <dd className="font-semibold text-[#202A33]">
                  {extraction?.summary.images ?? summary?.images ?? '—'}
                  {classification && (
                    <span className="ml-1 font-normal text-[#6D747A]">
                      ({classification.stats.content_images} figures)
                    </span>
                  )}
                </dd>
              </div>
            </dl>
          </div>

          <div className="rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] p-5">
            <h2 className="font-display text-lg font-semibold text-[#202A33]">Quick Actions</h2>
            <p className="mt-1 text-xs text-[#6D747A]">
              Explore AI analysis and structured extractions for this document.
            </p>

            <div className="mt-4 space-y-2.5">
              <button
                type="button"
                onClick={onAskAi}
                className="flex w-full items-center gap-2.5 rounded-md bg-[#226192] px-4 py-2.5 text-left text-xs font-semibold text-white transition hover:bg-[#1a4c73]"
              >
                <MessageSquare className="h-4 w-4 shrink-0 text-[#EF8557]" />
                Ask AI about this document
              </button>

              <button
                type="button"
                onClick={onExploreChunks}
                className="flex w-full items-center gap-2.5 rounded-md border border-[#DEDCD5] bg-white px-4 py-2.5 text-left text-xs font-semibold text-[#202A33] transition hover:border-[#226192]"
              >
                <Layers className="h-4 w-4 shrink-0 text-[#226192]" />
                Explore chunks
              </button>

              <button
                type="button"
                onClick={onCompareMethods}
                className="flex w-full items-center gap-2.5 rounded-md border border-[#DEDCD5] bg-white px-4 py-2.5 text-left text-xs font-semibold text-[#202A33] transition hover:border-[#226192]"
              >
                <GitCompare className="h-4 w-4 shrink-0 text-[#226192]" />
                Compare chunking methods
              </button>

              <button
                type="button"
                onClick={onViewTablesAndImages}
                className="flex w-full items-center gap-2.5 rounded-md border border-[#DEDCD5] bg-white px-4 py-2.5 text-left text-xs font-semibold text-[#202A33] transition hover:border-[#226192]"
              >
                <Table2 className="h-4 w-4 shrink-0 text-[#226192]" />
                View extracted tables and images
              </button>
            </div>
          </div>
        </aside>
      </div>
    </div>
  )
}
