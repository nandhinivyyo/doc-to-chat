import React from 'react'
import { FileUp } from 'lucide-react'

interface WorkspaceEmptyStateProps {
  onFocusUpload: () => void
}

export const WorkspaceEmptyState: React.FC<WorkspaceEmptyStateProps> = ({ onFocusUpload }) => {
  return (
    <div className="flex flex-col items-center justify-center rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] px-6 py-14 text-center">
      {/* Minimal Editorial PDF Sheet Illustration */}
      <svg
        width="72"
        height="72"
        viewBox="0 0 72 72"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        aria-hidden="true"
      >
        <rect
          x="14"
          y="10"
          width="38"
          height="50"
          rx="4"
          fill="#FFFFFF"
          stroke="#DEDCD5"
          strokeWidth="2"
        />
        <rect
          x="20"
          y="16"
          width="38"
          height="50"
          rx="4"
          fill="#FFFFFF"
          stroke="#226192"
          strokeWidth="2"
        />
        <path d="M46 16V26H58" stroke="#EF8557" strokeWidth="2" strokeLinecap="round" />
        <path d="M27 34H49" stroke="#226192" strokeWidth="2" strokeLinecap="round" />
        <path d="M27 42H49" stroke="#DEDCD5" strokeWidth="2" strokeLinecap="round" />
        <path d="M27 50H41" stroke="#EF8557" strokeWidth="2" strokeLinecap="round" />
      </svg>

      <h2 className="mt-5 font-display text-2xl font-semibold text-[#202A33]">
        Select or Upload a PDF to Begin
      </h2>
      <p className="mt-2 max-w-md text-sm leading-relaxed text-[#6D747A]">
        Upload a technical document on the left or pick an existing document from your library to view extracted tables, images, chunk comparisons, and AI insights.
      </p>

      <button
        type="button"
        onClick={onFocusUpload}
        className="mt-6 inline-flex items-center gap-2 rounded-md bg-[#226192] px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-[#1a4c73]"
      >
        <FileUp className="h-4 w-4" />
        Upload PDF Document
      </button>
    </div>
  )
}
