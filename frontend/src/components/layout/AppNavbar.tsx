import React, { useState } from 'react'
import {
  BarChart3,
  Files,
  FolderOpen,
  Home,
  Layers,
  LayoutGrid,
  Menu,
  MessageSquare,
  X,
} from 'lucide-react'
import type { DocumentSummary } from '../../types/document'
import type { NavSection } from '../../types/navigation'
import { AppLogo } from './AppLogo'

interface AppNavbarProps {
  activeSection: NavSection
  onNavigate: (section: NavSection) => void
  documents: DocumentSummary[]
  activeDocumentId: string | null
  onSelectDocument: (documentId: string) => void
}

const NAV_ITEMS: { id: NavSection; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { id: 'home', label: 'Home', icon: Home },
  { id: 'workspace', label: 'Workspace', icon: Layers },
  { id: 'documents', label: 'My Documents', icon: Files },
  { id: 'chunking', label: 'Chunking Studio', icon: LayoutGrid },
  { id: 'chat', label: 'AI Chat', icon: MessageSquare },
  { id: 'analytics', label: 'Analytics', icon: BarChart3 },
]

export const AppNavbar: React.FC<AppNavbarProps> = ({
  activeSection,
  onNavigate,
  documents,
  activeDocumentId,
  onSelectDocument,
}) => {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)

  const handleSelectNav = (section: NavSection) => {
    onNavigate(section)
    setMobileMenuOpen(false)
  }

  return (
    <header className="sticky top-0 z-40 border-b border-[#DEDCD5] bg-[#F8F7F4]/95 backdrop-blur-sm">
      <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-3.5 sm:px-6 lg:px-8">
        <AppLogo onClick={() => handleSelectNav('home')} />

        {/* Desktop Navigation */}
        <nav aria-label="Primary Navigation" className="hidden items-center gap-0.5 xl:gap-1 lg:flex">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon
            const isActive =
              activeSection === item.id ||
              (activeSection === 'viewer' && item.id === 'documents')
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => handleSelectNav(item.id)}
                aria-current={isActive ? 'page' : undefined}
                className={`relative inline-flex items-center gap-1.5 whitespace-nowrap rounded-md px-2.5 py-2 text-[13px] font-medium transition xl:px-3 ${
                  isActive
                    ? 'bg-[#226192]/10 text-[#226192]'
                    : 'text-[#6D747A] hover:bg-[#EAE6DE]/70 hover:text-[#202A33]'
                }`}
              >
                <Icon className="h-3.5 w-3.5 shrink-0" />
                <span>{item.label}</span>
                {isActive && (
                  <span
                    aria-hidden="true"
                    className="absolute bottom-0.5 left-2.5 right-2.5 h-0.5 rounded-full bg-[#EF8557]"
                  />
                )}
              </button>
            )
          })}
        </nav>

        {/* Right Controls: Active Document Switcher + Mobile Hamburger */}
        <div className="flex items-center gap-2.5">
          {documents.length > 0 && (
            <div className="hidden items-center gap-1.5 rounded-md border border-[#DEDCD5] bg-white px-2.5 py-1.5 sm:flex">
              <FolderOpen className="h-3.5 w-3.5 shrink-0 text-[#226192]" />
              <select
                value={activeDocumentId ?? ''}
                onChange={(e) => {
                  if (e.target.value) onSelectDocument(e.target.value)
                }}
                aria-label="Select processed document"
                className="max-w-[155px] truncate bg-transparent text-xs font-medium text-[#202A33] focus:outline-none"
              >
                {documents.map((doc) => (
                  <option key={doc.document_id} value={doc.document_id}>
                    {doc.document} ({doc.total_pages}p)
                  </option>
                ))}
              </select>
            </div>
          )}

          <button
            type="button"
            onClick={() => setMobileMenuOpen((prev) => !prev)}
            aria-label={mobileMenuOpen ? 'Close navigation menu' : 'Open navigation menu'}
            aria-expanded={mobileMenuOpen}
            className="inline-flex h-10 w-10 items-center justify-center rounded-md border border-[#DEDCD5] bg-white text-[#202A33] hover:bg-[#EAE6DE]/50 lg:hidden"
          >
            {mobileMenuOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
          </button>
        </div>
      </div>

      {/* Collapsible Mobile Drawer */}
      {mobileMenuOpen && (
        <div className="border-t border-[#DEDCD5] bg-[#F8F7F4] px-4 pb-4 pt-3 lg:hidden">
          {documents.length > 0 && (
            <div className="mb-3 flex items-center gap-2 rounded-md border border-[#DEDCD5] bg-white px-3 py-2 sm:hidden">
              <FolderOpen className="h-4 w-4 shrink-0 text-[#226192]" />
              <select
                value={activeDocumentId ?? ''}
                onChange={(e) => {
                  if (e.target.value) onSelectDocument(e.target.value)
                }}
                aria-label="Select processed document on mobile"
                className="w-full truncate bg-transparent text-sm font-medium text-[#202A33] focus:outline-none"
              >
                {documents.map((doc) => (
                  <option key={doc.document_id} value={doc.document_id}>
                    {doc.document} ({doc.total_pages}p)
                  </option>
                ))}
              </select>
            </div>
          )}

          <nav aria-label="Mobile Navigation" className="grid grid-cols-1 gap-1 sm:grid-cols-2">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon
              const isActive =
                activeSection === item.id ||
                (activeSection === 'viewer' && item.id === 'documents')
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => handleSelectNav(item.id)}
                  className={`flex min-h-[44px] items-center justify-between rounded-md px-3.5 py-2.5 text-sm font-medium transition ${
                    isActive
                      ? 'bg-[#226192] text-white'
                      : 'text-[#202A33] hover:bg-[#EAE6DE]'
                  }`}
                >
                  <span className="inline-flex items-center gap-2.5">
                    <Icon className="h-4 w-4 shrink-0" />
                    <span>{item.label}</span>
                  </span>
                  {isActive && (
                    <span className="h-2 w-2 rounded-full bg-[#EF8557]" aria-hidden="true" />
                  )}
                </button>
              )
            })}
          </nav>
        </div>
      )}
    </header>
  )
}
