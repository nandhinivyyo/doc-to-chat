import React from 'react'
import { FileText, Image as ImageIcon } from 'lucide-react'
import { resolveImageUrl } from '../../services/api'
import type { ChunkItem } from '../../types/document'

interface ImageChunksViewProps {
  images: ChunkItem[]
}

export const ImageChunksView: React.FC<ImageChunksViewProps> = ({ images }) => {
  if (images.length === 0) {
    return (
      <div className="rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] p-8 text-center text-sm text-[#6D747A]">
        No image chunks match the current filter for this document.
      </div>
    )
  }

  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
      {images.map((chunk) => {
        const imageId = String(chunk.metadata.image_id ?? chunk.chunk_id)
        const imageUrl = String(chunk.metadata.image_url ?? '')
        const documentName =
          typeof chunk.metadata.document_name === 'string' && chunk.metadata.document_name
            ? chunk.metadata.document_name
            : null
        const exhibitLabel =
          typeof chunk.metadata.exhibit_label === 'string' && chunk.metadata.exhibit_label
            ? chunk.metadata.exhibit_label
            : null
        const sectionHeading =
          typeof chunk.metadata.section_heading === 'string' && chunk.metadata.section_heading
            ? chunk.metadata.section_heading
            : null
        const caption =
          typeof chunk.metadata.caption === 'string' && chunk.metadata.caption
            ? chunk.metadata.caption
            : null
        const componentLabels = Array.isArray(chunk.metadata.component_labels)
          ? (chunk.metadata.component_labels as string[])
          : []
        const isComposite = Boolean(chunk.metadata.is_composite_diagram)
        const width = Number(chunk.metadata.width ?? 0)
        const height = Number(chunk.metadata.height ?? 0)
        const format = String(chunk.metadata.image_format ?? '').toUpperCase()

        return (
          <div
            key={chunk.chunk_id}
            className="flex flex-col overflow-hidden rounded-lg border border-[#DEDCD5] bg-white"
          >
            <div className="flex h-56 items-center justify-center bg-[#F8F7F4] p-3">
              {imageUrl ? (
                <img
                  src={resolveImageUrl(imageUrl)}
                  alt={caption ?? `${imageId} on page ${chunk.page}`}
                  loading="lazy"
                  className="max-h-full max-w-full rounded object-contain"
                />
              ) : (
                <ImageIcon className="h-10 w-10 text-[#6D747A]" />
              )}
            </div>

            <div className="flex flex-1 flex-col justify-between space-y-2 border-t border-[#DEDCD5] p-4 text-xs">
              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    {exhibitLabel && (
                      <span className="rounded bg-[#EF8557]/15 px-2 py-0.5 font-semibold text-[#b5532a]">
                        {exhibitLabel}
                      </span>
                    )}
                    <span className="font-mono font-semibold text-[#226192]">{imageId}</span>
                    {isComposite && (
                      <span className="rounded bg-[#226192]/10 px-1.5 py-0.5 text-[10px] font-semibold text-[#226192]">
                        Complete Diagram
                      </span>
                    )}
                  </div>
                  <span className="rounded border border-[#DEDCD5] bg-[#F8F7F4] px-2 py-0.5 font-medium text-[#202A33]">
                    Page {chunk.page}
                  </span>
                </div>

                {documentName && (
                  <p
                    className="inline-flex max-w-full items-center gap-1 truncate text-[11px] text-[#6D747A]"
                    title={documentName}
                  >
                    <FileText className="h-3 w-3 shrink-0" />
                    <span className="truncate">{documentName}</span>
                  </p>
                )}

                {caption && <p className="font-medium text-[#202A33]">{caption}</p>}

                {sectionHeading && sectionHeading !== caption && (
                  <p className="text-[#6D747A]">Section: {sectionHeading}</p>
                )}

                {componentLabels.length > 0 && (
                  <div className="flex flex-wrap gap-1 pt-1">
                    {componentLabels.slice(0, 5).map((comp) => (
                      <span
                        key={comp}
                        className="rounded border border-[#C6DCEB] bg-[#EEF5FA] px-1.5 py-0.5 text-[10px] font-medium text-[#226192]"
                      >
                        {comp}
                      </span>
                    ))}
                    {componentLabels.length > 5 && (
                      <span className="text-[10px] text-[#6D747A]">
                        +{componentLabels.length - 5} more
                      </span>
                    )}
                  </div>
                )}
              </div>

              <p className="pt-1 text-[#6D747A]">
                {width} × {height} px {format ? `· ${format}` : ''}
              </p>
            </div>
          </div>
        )
      })}
    </div>
  )
}
