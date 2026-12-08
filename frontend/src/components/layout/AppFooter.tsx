import React from 'react'
import type { NavSection } from '../../types/navigation'
import { AppLogo } from './AppLogo'

interface AppFooterProps {
  onNavigate: (section: NavSection) => void
}

export const AppFooter: React.FC<AppFooterProps> = ({ onNavigate }) => {
  return (
    <footer className="mt-16 border-t border-[#DEDCD5] bg-[#F8F7F4]">
      <div className="mx-auto flex max-w-7xl flex-col gap-6 px-4 py-10 sm:px-6 md:flex-row md:items-center md:justify-between lg:px-8">
        <div className="max-w-md space-y-2">
          <AppLogo onClick={() => onNavigate('home')} compact />
          <p className="text-sm leading-relaxed text-[#6D747A]">
            An AI-powered document intelligence platform that transforms PDFs into searchable, understandable and interactive knowledge.
          </p>
        </div>

        <nav aria-label="Footer Navigation" className="flex flex-wrap gap-x-6 gap-y-2 text-sm">
          {(
            [
              { id: 'home', label: 'Home' },
              { id: 'workspace', label: 'Workspace' },
              { id: 'documents', label: 'My Documents' },
              { id: 'chunking', label: 'Chunking Studio' },
              { id: 'chat', label: 'AI Chat' },
              { id: 'analytics', label: 'Analytics' },
            ] as { id: NavSection; label: string }[]
          ).map((link) => (
            <button
              key={link.id}
              type="button"
              onClick={() => onNavigate(link.id)}
              className="font-medium text-[#6D747A] transition hover:text-[#226192]"
            >
              {link.label}
            </button>
          ))}
        </nav>
      </div>
    </footer>
  )
}
