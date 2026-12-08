import React from 'react'
import {
  ArrowRight,
  GitCompare,
  Layers,
  MessageSquare,
  Search,
  Table2,
} from 'lucide-react'

interface DocumentQuickActionsProps {
  onExploreChunks: () => void
  onCompareMethods: () => void
  onOpenSemanticSearch: () => void
  onChatWithDocument: () => void
  onViewTablesAndImages: () => void
}

export const DocumentQuickActions: React.FC<DocumentQuickActionsProps> = ({
  onExploreChunks,
  onCompareMethods,
  onOpenSemanticSearch,
  onChatWithDocument,
  onViewTablesAndImages,
}) => {
  const actions = [
    {
      label: 'Explore Chunks',
      description: 'Inspect generated text passages across all eight chunking strategies.',
      icon: Layers,
      onClick: onExploreChunks,
      primary: false,
    },
    {
      label: 'Compare Chunking Methods',
      description: 'Review quality scores and select the best-performing strategy.',
      icon: GitCompare,
      onClick: onCompareMethods,
      primary: false,
    },
    {
      label: 'Open Semantic Search',
      description: 'Query vector similarity across the active document index.',
      icon: Search,
      onClick: onOpenSemanticSearch,
      primary: false,
    },
    {
      label: 'Chat with Document',
      description: 'Ask questions and receive grounded answers with source citations.',
      icon: MessageSquare,
      onClick: onChatWithDocument,
      primary: true,
    },
    {
      label: 'View Tables and Images',
      description: 'Inspect structured extracted tables, captions, and document figures.',
      icon: Table2,
      onClick: onViewTablesAndImages,
      primary: false,
    },
  ]

  return (
    <div className="rounded-lg border border-[#DEDCD5] bg-white p-6">
      <div className="border-b border-[#DEDCD5] pb-4">
        <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#226192]">
          Next Steps
        </p>
        <h2 className="mt-1 font-display text-xl font-semibold text-[#202A33]">
          Document Quick Actions
        </h2>
        <p className="mt-1 text-xs text-[#6D747A]">
          Continue directly to the inspection, evaluation, search, or conversation tools for this document.
        </p>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
        {actions.map((action) => {
          const Icon = action.icon
          return (
            <button
              key={action.label}
              type="button"
              onClick={action.onClick}
              className={`group flex items-start justify-between gap-3 rounded-md border p-4 text-left transition focus:outline-none focus-visible:ring-2 focus-visible:ring-[#226192] ${
                action.primary
                  ? 'border-[#226192] bg-[#226192] text-white hover:bg-[#1a4c73]'
                  : 'border-[#DEDCD5] bg-[#F8F7F4] text-[#202A33] hover:border-[#226192] hover:bg-white'
              }`}
            >
              <div className="flex items-start gap-3">
                <span
                  className={`mt-0.5 inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md ${
                    action.primary
                      ? 'bg-white/15 text-white'
                      : 'border border-[#DEDCD5] bg-white text-[#226192]'
                  }`}
                >
                  <Icon className="h-4 w-4" />
                </span>
                <div>
                  <p className="text-sm font-semibold">{action.label}</p>
                  <p
                    className={`mt-0.5 text-xs leading-relaxed ${
                      action.primary ? 'text-white/85' : 'text-[#6D747A]'
                    }`}
                  >
                    {action.description}
                  </p>
                </div>
              </div>
              <ArrowRight
                className={`mt-1 h-4 w-4 shrink-0 transition group-hover:translate-x-0.5 ${
                  action.primary ? 'text-[#EF8557]' : 'text-[#6D747A] group-hover:text-[#226192]'
                }`}
              />
            </button>
          )
        })}
      </div>
    </div>
  )
}
