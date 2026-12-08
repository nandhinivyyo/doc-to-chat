import React from 'react'
import {
  ArrowUpRight,
  Award,
  FileSearch,
  Image as ImageIcon,
  LayoutGrid,
  MessageSquare,
  Search,
  Table2,
} from 'lucide-react'
import type { NavSection, WorkspaceTabTarget } from '../../types/navigation'

export interface FeatureDestination {
  section: NavSection
  workspaceTab?: WorkspaceTabTarget
}

interface FeatureGridProps {
  onSelectFeature: (dest: FeatureDestination) => void
}

const FEATURES: {
  title: string
  description: string
  icon: React.ComponentType<{ className?: string }>
  destination: FeatureDestination
}[] = [
  {
    title: 'Intelligent PDF Extraction',
    description:
      'Isolate clean document prose, structured tables, and meaningful figures while filtering repeated headers, footers, and decorative logos.',
    icon: FileSearch,
    destination: { section: 'workspace', workspaceTab: 'raw' },
  },
  {
    title: 'Eight-Method Chunking Studio',
    description:
      'Generate and inspect chunks across Fixed-Size, Token, Sentence, Paragraph, Recursive, Sliding-Window, Semantic, and Section-Based strategies.',
    icon: LayoutGrid,
    destination: { section: 'chunking' },
  },
  {
    title: 'Chunk Quality Evaluation',
    description:
      'Score every chunking method automatically on boundary integrity, coherence, coverage, and size consistency to activate the optimal strategy.',
    icon: Award,
    destination: { section: 'chunking' },
  },
  {
    title: 'Semantic Search',
    description:
      'Query vector similarity indexes powered by sentence embeddings to pinpoint matching passages across active document chunks.',
    icon: Search,
    destination: { section: 'chat' },
  },
  {
    title: 'Table Retrieval',
    description:
      'Locate exact tables by number, caption, or section and inspect preserved rows, headers, and footnotes inside chat responses.',
    icon: Table2,
    destination: { section: 'chat' },
  },
  {
    title: 'Image Retrieval',
    description:
      'Retrieve figures and exhibits by label, caption, or visual context and view the original extracted images inline with citations.',
    icon: ImageIcon,
    destination: { section: 'chat' },
  },
  {
    title: 'AI Document Chat',
    description:
      'Ask conversational questions grounded strictly in retrieved document context with verifiable page-level source citations.',
    icon: MessageSquare,
    destination: { section: 'chat' },
  },
]

export const FeatureGrid: React.FC<FeatureGridProps> = ({ onSelectFeature }) => {
  return (
    <section aria-label="Platform Capabilities" className="space-y-6">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#226192]">
            Capabilities
          </p>
          <h2 className="mt-1 font-display text-2xl font-semibold text-[#202A33] sm:text-3xl">
            Built for Accurate Document Intelligence
          </h2>
        </div>
        <p className="max-w-md text-sm text-[#6D747A]">
          Select any capability to jump directly into its interactive workspace tool.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
        {FEATURES.map((feat, idx) => {
          const Icon = feat.icon
          const isWide = idx === FEATURES.length - 1
          return (
            <button
              key={feat.title}
              type="button"
              onClick={() => onSelectFeature(feat.destination)}
              className={`group flex flex-col justify-between rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] p-6 text-left transition hover:border-[#226192] hover:bg-white focus:outline-none focus-visible:ring-2 focus-visible:ring-[#226192] ${
                isWide ? 'md:col-span-2 lg:col-span-3' : ''
              }`}
            >
              <div>
                <div className="flex items-center justify-between">
                  <span className="inline-flex h-10 w-10 items-center justify-center rounded-md border border-[#DEDCD5] bg-white text-[#226192] transition group-hover:border-[#226192]/30 group-hover:bg-[#226192] group-hover:text-white">
                    <Icon className="h-4 w-4" />
                  </span>
                  <ArrowUpRight className="h-4 w-4 text-[#6D747A] transition group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-[#EF8557]" />
                </div>

                <h3 className="mt-5 text-base font-semibold text-[#202A33]">{feat.title}</h3>
                <p className="mt-2 max-w-3xl text-sm leading-relaxed text-[#6D747A]">
                  {feat.description}
                </p>
              </div>
            </button>
          )
        })}
      </div>
    </section>
  )
}
