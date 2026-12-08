import React from 'react'
import { ArrowRight, FileUp, Layers, MessageSquare, Sparkles } from 'lucide-react'
import type { DocumentSummary } from '../../types/document'

interface HeroSectionProps {
  onUploadDocument: () => void
  onExploreWorkspace: () => void
  documentCount: number
  latestDocument?: DocumentSummary
}

export const HeroSection: React.FC<HeroSectionProps> = ({
  onUploadDocument,
  onExploreWorkspace,
  documentCount,
  latestDocument,
}) => {
  return (
    <section className="rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] px-6 py-12 sm:px-10 lg:px-14 lg:py-16">
      <div className="grid grid-cols-1 items-center gap-10 lg:grid-cols-12 lg:gap-12">
        <div className="space-y-6 lg:col-span-7">
          <p className="inline-flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.18em] text-[#226192]">
            <span className="h-1.5 w-1.5 rounded-full bg-[#EF8557]" aria-hidden="true" />
            Intelligent Document Assistant
          </p>

          <h1 className="font-display text-4xl font-semibold leading-[1.12] tracking-tight text-[#202A33] sm:text-5xl lg:text-[54px]">
            Turn Documents Into Intelligence.
          </h1>

          <p className="max-w-2xl text-base leading-relaxed text-[#6D747A] sm:text-lg">
            Upload your PDFs, explore their content, compare intelligent chunking strategies, and get accurate answers through AI-powered document conversations.
          </p>

          <div className="flex flex-wrap items-center gap-3.5 pt-2">
            <button
              type="button"
              onClick={onUploadDocument}
              className="inline-flex min-h-[46px] items-center gap-2 rounded-md bg-[#226192] px-6 py-3 text-sm font-semibold text-white transition hover:bg-[#1a4c73] focus:outline-none focus-visible:ring-2 focus-visible:ring-[#226192] focus-visible:ring-offset-2"
            >
              <FileUp className="h-4 w-4" />
              Upload Your Document
            </button>

            <button
              type="button"
              onClick={onExploreWorkspace}
              className="inline-flex min-h-[46px] items-center gap-2 rounded-md border border-[#DEDCD5] bg-white px-6 py-3 text-sm font-semibold text-[#202A33] transition hover:border-[#226192] hover:text-[#226192] focus:outline-none focus-visible:ring-2 focus-visible:ring-[#226192]"
            >
              Explore Workspace
              <ArrowRight className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Minimal Editorial Overview Panel */}
        <div className="lg:col-span-5">
          <div className="rounded-lg border border-[#DEDCD5] bg-white p-6">
            <div className="flex items-center justify-between border-b border-[#DEDCD5] pb-4">
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#6D747A]">
                  Platform Snapshot
                </p>
                <p className="mt-1 font-display text-lg font-medium text-[#202A33]">
                  Multimodal PDF Intelligence
                </p>
              </div>
              <span className="inline-flex h-9 w-9 items-center justify-center rounded-md bg-[#EAE6DE] text-[#226192]">
                <Sparkles className="h-4 w-4" />
              </span>
            </div>

            <dl className="mt-5 divide-y divide-[#DEDCD5] text-sm">
              <div className="flex items-center justify-between py-3">
                <dt className="inline-flex items-center gap-2 text-[#6D747A]">
                  <Layers className="h-4 w-4 text-[#226192]" />
                  <span>Indexed Library</span>
                </dt>
                <dd className="font-semibold text-[#202A33]">
                  {documentCount === 1 ? '1 PDF' : `${documentCount} PDFs`}
                </dd>
              </div>

              <div className="flex items-center justify-between py-3">
                <dt className="inline-flex items-center gap-2 text-[#6D747A]">
                  <Sparkles className="h-4 w-4 text-[#EF8557]" />
                  <span>Chunking Engine</span>
                </dt>
                <dd className="font-semibold text-[#202A33]">8 Evaluated Strategies</dd>
              </div>

              <div className="flex items-center justify-between py-3">
                <dt className="inline-flex items-center gap-2 text-[#6D747A]">
                  <MessageSquare className="h-4 w-4 text-[#226192]" />
                  <span>Retrieval Scope</span>
                </dt>
                <dd className="font-semibold text-[#202A33]">Text, Tables &amp; Figures</dd>
              </div>
            </dl>

            {latestDocument && (
              <div className="mt-4 rounded-md border border-[#DEDCD5] bg-[#F8F7F4] p-3.5">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-[#6D747A]">
                  Active Workspace Document
                </p>
                <p className="mt-1 truncate text-sm font-semibold text-[#202A33]">
                  {latestDocument.document}
                </p>
                <p className="mt-0.5 text-xs text-[#6D747A]">
                  {latestDocument.total_pages} pages · {latestDocument.tables} tables ·{' '}
                  {latestDocument.images} images
                </p>
              </div>
            )}
          </div>
        </div>
      </div>
    </section>
  )
}
