import React from 'react'
import type { DocumentSummary } from '../../types/document'
import type { NavSection } from '../../types/navigation'
import { AppFooter } from './AppFooter'
import { AppNavbar } from './AppNavbar'

interface AppLayoutProps {
  activeSection: NavSection
  onNavigate: (section: NavSection) => void
  documents: DocumentSummary[]
  activeDocumentId: string | null
  onSelectDocument: (documentId: string) => void
  children: React.ReactNode
}

export const AppLayout: React.FC<AppLayoutProps> = ({
  activeSection,
  onNavigate,
  documents,
  activeDocumentId,
  onSelectDocument,
  children,
}) => {
  return (
    <div className="flex min-h-screen flex-col bg-[#EAE6DE] text-[#202A33]">
      <AppNavbar
        activeSection={activeSection}
        onNavigate={onNavigate}
        documents={documents}
        activeDocumentId={activeDocumentId}
        onSelectDocument={onSelectDocument}
      />

      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-8 sm:px-6 lg:px-8 lg:py-10">
        {children}
      </main>

      <AppFooter onNavigate={onNavigate} />
    </div>
  )
}
