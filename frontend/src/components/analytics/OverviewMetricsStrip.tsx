import React from 'react'
import { Files, FileText, Image as ImageIcon, Layers, Table2 } from 'lucide-react'
import type { DocumentSummary } from '../../types/document'

interface OverviewMetricsStripProps {
  documents: DocumentSummary[]
}

export const OverviewMetricsStrip: React.FC<OverviewMetricsStripProps> = ({ documents }) => {
  const totalDocs = documents.length
  const totalPages = documents.reduce((acc, doc) => acc + (doc.total_pages || 0), 0)
  const totalTextBlocks = documents.reduce((acc, doc) => acc + (doc.text_items || 0), 0)
  const totalTables = documents.reduce((acc, doc) => acc + (doc.tables || 0), 0)
  const totalImages = documents.reduce((acc, doc) => acc + (doc.images || 0), 0)

  const cards = [
    {
      label: 'Uploaded Documents',
      value: totalDocs.toLocaleString(),
      icon: Files,
      accent: 'text-[#226192]',
    },
    {
      label: 'Pages Processed',
      value: totalPages.toLocaleString(),
      icon: Layers,
      accent: 'text-[#202A33]',
    },
    {
      label: 'Text Blocks Extracted',
      value: totalTextBlocks.toLocaleString(),
      icon: FileText,
      accent: 'text-[#226192]',
    },
    {
      label: 'Tables Extracted',
      value: totalTables.toLocaleString(),
      icon: Table2,
      accent: 'text-[#202A33]',
    },
    {
      label: 'Images Extracted',
      value: totalImages.toLocaleString(),
      icon: ImageIcon,
      accent: 'text-[#EF8557]',
    },
  ]

  return (
    <section aria-label="Workspace Corpus Overview" className="space-y-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h2 className="font-display text-xl font-semibold text-[#202A33]">
            Workspace Corpus Overview
          </h2>
          <p className="text-xs text-[#6D747A]">
            Aggregated totals directly from uploaded document summaries ({totalDocs}{' '}
            {totalDocs === 1 ? 'document' : 'documents'}).
          </p>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        {cards.map((card) => {
          const Icon = card.icon
          return (
            <div
              key={card.label}
              className="rounded-lg border border-[#DEDCD5] bg-white p-4 transition-colors hover:border-[#C8C5BC]"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] font-semibold uppercase tracking-wide text-[#6D747A]">
                  {card.label}
                </span>
                <Icon className={`h-4 w-4 shrink-0 ${card.accent}`} />
              </div>
              <p className={`mt-2.5 font-display text-2xl font-semibold ${card.accent}`}>
                {card.value}
              </p>
            </div>
          )
        })}
      </div>
    </section>
  )
}
