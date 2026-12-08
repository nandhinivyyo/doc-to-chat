import React from 'react'
import {
  Database,
  Eye,
  FileText,
  Image as ImageIcon,
  Layers,
  LayoutGrid,
  ScanSearch,
  Table2,
  X,
} from 'lucide-react'
import type {
  ChunkingSelectionStatusResponse,
  ClassifiedDocumentResponse,
  DocumentExtractionResponse,
  DocumentSummary,
} from '../../types/document'

interface DocumentContextSidebarProps {
  summary: DocumentSummary | null
  extraction: DocumentExtractionResponse | null
  classification: ClassifiedDocumentResponse | null
  activeSelection: ChunkingSelectionStatusResponse | null
  onOpenPdf: () => void
  onOpenChunkingStudio: () => void
  onExploreExtractedContent: () => void
  onCloseMobileDrawer?: () => void
}

export const DocumentContextSidebar: React.FC<DocumentContextSidebarProps> = ({
  summary,
  extraction,
  classification,
  activeSelection,
  onOpenPdf,
  onOpenChunkingStudio,
  onExploreExtractedContent,
  onCloseMobileDrawer,
}) => {
  const docName = summary?.document ?? extraction?.summary.document ?? 'Selected Document'
  const pages = summary?.total_pages ?? extraction?.summary.total_pages ?? 0
  const textItems = summary?.text_items ?? extraction?.summary.text_items ?? 0
  const cleanTextItems = classification?.stats.clean_text_items
  const tablesCount = summary?.tables ?? extraction?.summary.tables ?? 0
  const imagesCount = summary?.images ?? extraction?.summary.images ?? 0
  const contentImages = classification?.stats.content_images

  return (
    <div className="flex flex-col space-y-5 lg:sticky lg:top-4">
      <div className="space-y-4">
        <div className="flex items-start justify-between gap-2 border-b border-[#DEDCD5] pb-3.5">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#226192]">
              Document Context
            </p>
            <h3 className="mt-1 line-clamp-2 text-sm font-semibold text-[#202A33]">{docName}</h3>
          </div>
          {onCloseMobileDrawer && (
            <button
              type="button"
              onClick={onCloseMobileDrawer}
              aria-label="Close document context drawer"
              className="rounded-md border border-[#DEDCD5] bg-white p-1.5 text-[#202A33] hover:border-[#226192]"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>

        <dl className="divide-y divide-[#DEDCD5] rounded-md border border-[#DEDCD5] bg-[#F8F7F4] px-3.5 text-xs">
          <div className="flex items-center justify-between py-2.5">
            <dt className="inline-flex items-center gap-1.5 text-[#6D747A]">
              <Layers className="h-3.5 w-3.5 text-[#226192]" />
              Pages
            </dt>
            <dd className="font-semibold text-[#202A33]">{pages}</dd>
          </div>

          <div className="flex items-center justify-between py-2.5">
            <dt className="inline-flex items-center gap-1.5 text-[#6D747A]">
              <FileText className="h-3.5 w-3.5 text-[#226192]" />
              Extracted Text
            </dt>
            <dd className="font-semibold text-[#202A33]">
              {textItems}
              {cleanTextItems !== undefined && (
                <span className="ml-1 font-normal text-[#6D747A]">({cleanTextItems} clean)</span>
              )}
            </dd>
          </div>

          <div className="flex items-center justify-between py-2.5">
            <dt className="inline-flex items-center gap-1.5 text-[#6D747A]">
              <Table2 className="h-3.5 w-3.5 text-[#226192]" />
              Tables
            </dt>
            <dd className="font-semibold text-[#202A33]">{tablesCount}</dd>
          </div>

          <div className="flex items-center justify-between py-2.5">
            <dt className="inline-flex items-center gap-1.5 text-[#6D747A]">
              <ImageIcon className="h-3.5 w-3.5 text-[#EF8557]" />
              Images
            </dt>
            <dd className="font-semibold text-[#202A33]">
              {imagesCount}
              {contentImages !== undefined && (
                <span className="ml-1 font-normal text-[#6D747A]">({contentImages} figures)</span>
              )}
            </dd>
          </div>

          <div className="py-2.5">
            <dt className="inline-flex items-center gap-1.5 text-[#6D747A]">
              <Database className="h-3.5 w-3.5 text-[#226192]" />
              Active Chunking Method
            </dt>
            <dd className="mt-1 font-semibold text-[#226192]">
              {activeSelection?.has_selection && activeSelection.selected_method_label
                ? activeSelection.selected_method_label
                : 'Default (All stores)'}
            </dd>
          </div>
        </dl>
      </div>

      <div className="space-y-2 border-t border-[#DEDCD5] pt-4">
        <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#6D747A]">
          Quick Actions
        </p>

        <button
          type="button"
          onClick={() => {
            onOpenPdf()
            onCloseMobileDrawer?.()
          }}
          className="flex w-full items-center gap-2 rounded-md border border-[#DEDCD5] bg-white px-3 py-2 text-xs font-semibold text-[#202A33] transition hover:border-[#226192] hover:text-[#226192]"
        >
          <Eye className="h-3.5 w-3.5 text-[#226192]" />
          Open PDF
        </button>

        <button
          type="button"
          onClick={() => {
            onOpenChunkingStudio()
            onCloseMobileDrawer?.()
          }}
          className="flex w-full items-center gap-2 rounded-md border border-[#DEDCD5] bg-white px-3 py-2 text-xs font-semibold text-[#202A33] transition hover:border-[#226192] hover:text-[#226192]"
        >
          <LayoutGrid className="h-3.5 w-3.5 text-[#226192]" />
          Open Chunking Studio
        </button>

        <button
          type="button"
          onClick={() => {
            onExploreExtractedContent()
            onCloseMobileDrawer?.()
          }}
          className="flex w-full items-center gap-2 rounded-md border border-[#DEDCD5] bg-white px-3 py-2 text-xs font-semibold text-[#202A33] transition hover:border-[#226192] hover:text-[#226192]"
        >
          <ScanSearch className="h-3.5 w-3.5 text-[#EF8557]" />
          Explore extracted content
        </button>
      </div>
    </div>
  )
}
