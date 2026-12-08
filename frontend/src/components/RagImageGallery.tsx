import React, { useState } from 'react'
import { Image as ImageIcon, Loader2 } from 'lucide-react'
import { resolveImageUrl } from '../services/api'
import type { RagImageAttachment } from '../types/document'

interface RagImageGalleryProps {
  images: RagImageAttachment[]
}

export const RagImageGallery: React.FC<RagImageGalleryProps> = ({ images }) => {
  const [failedUrls, setFailedUrls] = useState<Record<string, boolean>>({})
  const [loadedUrls, setLoadedUrls] = useState<Record<string, boolean>>({})

  if (images.length === 0) return null

  return (
    <div
      className={`mt-3 grid grid-cols-1 gap-3 ${
        images.length > 1 ? 'sm:grid-cols-2' : ''
      }`}
    >
      {images.map((img) => {
        const resolvedUrl = resolveImageUrl(img.image_url)
        const hasFailed = Boolean(failedUrls[resolvedUrl])
        const isLoaded = Boolean(loadedUrls[resolvedUrl])
        const components = img.component_labels ?? []

        return (
          <figure
            key={`${img.document_id ?? 'doc'}-${img.image_id}-${img.page_number}`}
            className="overflow-hidden rounded-lg border border-[#DEDCD5] bg-[#F8F7F4]"
          >
            <div className="relative flex h-60 items-center justify-center bg-white p-3">
              {!hasFailed && img.image_url ? (
                <>
                  {!isLoaded && (
                    <div className="absolute inset-0 flex items-center justify-center bg-[#F8F7F4]/70">
                      <Loader2 className="h-5 w-5 animate-spin text-[#226192]" />
                    </div>
                  )}
                  <img
                    src={resolvedUrl}
                    alt={img.caption ?? `${img.image_id} on page ${img.page_number}`}
                    loading="lazy"
                    onLoad={() =>
                      setLoadedUrls((prev) => ({ ...prev, [resolvedUrl]: true }))
                    }
                    onError={() =>
                      setFailedUrls((prev) => ({ ...prev, [resolvedUrl]: true }))
                    }
                    className="max-h-full max-w-full rounded object-contain"
                  />
                </>
              ) : (
                <div className="flex flex-col items-center gap-1.5 text-[#6D747A]">
                  <ImageIcon className="h-8 w-8" />
                  <span className="text-[11px]">Image unavailable</span>
                </div>
              )}
            </div>

            <figcaption className="space-y-1.5 border-t border-[#DEDCD5] p-3 text-xs">
              <div className="flex flex-wrap items-center gap-1.5">
                {img.exhibit_label && (
                  <span className="rounded bg-[#EF8557]/15 px-2 py-0.5 font-semibold text-[#b5532a]">
                    {img.exhibit_label}
                  </span>
                )}
                <span className="font-mono text-[11px] font-semibold text-[#226192]">
                  {img.image_id}
                </span>
                {img.document_name && (
                  <span
                    className="max-w-[160px] truncate rounded border border-[#DEDCD5] bg-white px-1.5 py-0.5 text-[11px] text-[#6D747A]"
                    title={img.document_name}
                  >
                    {img.document_name}
                  </span>
                )}
                <span className="ml-auto rounded border border-[#DEDCD5] bg-white px-2 py-0.5 font-medium text-[#202A33]">
                  Page {img.page_number}
                </span>
              </div>

              {img.caption && (
                <p className="font-medium leading-snug text-[#202A33]">{img.caption}</p>
              )}

              {img.section_heading && img.section_heading !== img.caption && (
                <p className="text-[11px] text-[#6D747A]">Section: {img.section_heading}</p>
              )}

              {components.length > 0 && (
                <div className="flex flex-wrap gap-1 pt-1">
                  {components.slice(0, 6).map((comp) => (
                    <span
                      key={comp}
                      className="rounded border border-[#C6DCEB] bg-[#EEF5FA] px-1.5 py-0.5 text-[10px] font-medium text-[#226192]"
                    >
                      {comp}
                    </span>
                  ))}
                  {components.length > 6 && (
                    <span className="text-[10px] text-[#6D747A]">
                      +{components.length - 6} more
                    </span>
                  )}
                </div>
              )}
            </figcaption>
          </figure>
        )
      })}
    </div>
  )
}
