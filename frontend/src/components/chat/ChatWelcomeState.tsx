import React, { useMemo } from 'react'
import { Sparkles } from 'lucide-react'
import type {
  ClassifiedDocumentResponse,
  DocumentExtractionResponse,
} from '../../types/document'

interface ChatWelcomeStateProps {
  documentName: string
  extraction?: DocumentExtractionResponse | null
  classification?: ClassifiedDocumentResponse | null
  onSelectSuggestion: (question: string) => void
}

function buildDynamicSuggestions(
  extraction?: DocumentExtractionResponse | null,
  classification?: ClassifiedDocumentResponse | null,
): string[] {
  const suggestions: string[] = [
    'What is this document overall about?',
    'What are the main sections covered in this document?',
  ]

  // Dynamic table prompt based on actual extracted tables in this document
  const firstTable = classification?.tables?.[0]
  if (firstTable) {
    const tblNum =
      typeof firstTable.metadata?.table_number === 'string' && firstTable.metadata.table_number
        ? firstTable.metadata.table_number
        : null
    const tblCap =
      typeof firstTable.metadata?.caption === 'string' && firstTable.metadata.caption
        ? firstTable.metadata.caption
        : null

    if (tblNum) {
      suggestions.push(`Show me ${tblNum}.`)
    } else if (tblCap) {
      suggestions.push(`Show me the table: ${tblCap.slice(0, 60)}.`)
    } else {
      suggestions.push('Show me the extracted tables in this document.')
    }
  } else if ((extraction?.summary.tables ?? 0) > 0) {
    suggestions.push('Show me the key tables in this document.')
  }

  // Dynamic image prompt based on actual non-decorative figures in this document
  const contentImages = (classification?.images ?? []).filter((img) => !img.is_decorative)
  if (contentImages.length > 0) {
    const firstImg = contentImages[0]
    const label =
      typeof firstImg.metadata?.exhibit_label === 'string' && firstImg.metadata.exhibit_label
        ? firstImg.metadata.exhibit_label
        : null
    const caption =
      typeof firstImg.metadata?.caption === 'string' && firstImg.metadata.caption
        ? firstImg.metadata.caption
        : null

    if (label) {
      suggestions.push(`Show me ${label}.`)
    } else if (caption) {
      suggestions.push(`Find the image for ${caption.slice(0, 50)}.`)
    } else {
      suggestions.push('Show the figures extracted from this document.')
    }
  } else if ((extraction?.summary.images ?? 0) > 0) {
    suggestions.push('Show me the extracted figures in this document.')
  }

  // Dynamic topic prompt from actual document section headings
  const headings = Array.from(
    new Set(
      (classification?.text ?? [])
        .filter((item) => !item.is_boilerplate && item.section_heading)
        .map((item) => (item.section_heading ?? '').replace(/[:.\s]+$/, '').trim())
        .filter(
          (h) =>
            h.length >= 6 &&
            h.length <= 65 &&
            !h.toLowerCase().includes('introduction') &&
            !h.toLowerCase().startsWith('technical guidance document'),
        ),
    ),
  )
  if (headings.length > 0 && suggestions.length < 5) {
    suggestions.push(`Explain ${headings[0]}.`)
  }

  return suggestions.slice(0, 5)
}

export const ChatWelcomeState: React.FC<ChatWelcomeStateProps> = ({
  documentName,
  extraction,
  classification,
  onSelectSuggestion,
}) => {
  const suggestions = useMemo(
    () => buildDynamicSuggestions(extraction, classification),
    [extraction, classification],
  )

  return (
    <div className="mx-auto flex max-w-2xl flex-col items-center justify-center px-4 py-10 text-center">
      <span className="inline-flex h-11 w-11 items-center justify-center rounded-md border border-[#DEDCD5] bg-white text-[#226192]">
        <Sparkles className="h-5 w-5 text-[#EF8557]" />
      </span>

      <h3 className="mt-5 font-display text-2xl font-semibold text-[#202A33] sm:text-3xl">
        What would you like to discover?
      </h3>

      <p className="mt-2.5 max-w-xl text-sm leading-relaxed text-[#6D747A]">
        Ask anything about your document. I can find relevant information, retrieve original tables and display extracted images.
      </p>

      <p className="mt-2 text-xs font-medium text-[#226192]">
        Active Document: <span className="text-[#202A33]">{documentName}</span>
      </p>

      <div className="mt-7 w-full">
        <p className="mb-3 text-[11px] font-semibold uppercase tracking-[0.14em] text-[#6D747A]">
          Suggested Questions for This Document
        </p>
        <div className="flex flex-wrap justify-center gap-2">
          {suggestions.map((q) => (
            <button
              key={q}
              type="button"
              onClick={() => onSelectSuggestion(q)}
              className="rounded-md border border-[#DEDCD5] bg-white px-3.5 py-2 text-left text-xs font-medium text-[#202A33] transition hover:border-[#226192] hover:bg-[#226192]/5 hover:text-[#226192]"
            >
              {q}
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}
