import React, { useRef, useState } from 'react'
import { AlertCircle, CheckCircle2, FileText, FileUp, Loader2 } from 'lucide-react'

interface FileUploadProps {
  onUpload: (files: File[]) => Promise<void>
  isUploading: boolean
  uploadStatus: string | null
  error: string | null
}

export const FileUpload: React.FC<FileUploadProps> = ({
  onUpload,
  isUploading,
  uploadStatus,
  error,
}) => {
  const inputRef = useRef<HTMLInputElement | null>(null)
  const [isDragging, setIsDragging] = useState(false)
  const [selectedLabel, setSelectedLabel] = useState<string | null>(null)

  const handleFiles = async (fileList: FileList | File[] | null | undefined) => {
    if (!fileList || fileList.length === 0) return
    const files = Array.from(fileList)
    setSelectedLabel(
      files.length === 1 ? files[0].name : `${files.length} PDF files selected`,
    )
    await onUpload(files)
  }

  return (
    <div
      id="workspace-upload"
      className="rounded-lg border border-[#DEDCD5] bg-white p-6"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#226192]">
            PDF Ingestion
          </p>
          <h2 className="mt-1 font-display text-xl font-semibold text-[#202A33]">
            Upload PDF Documents
          </h2>
          <p className="mt-1 text-sm text-[#6D747A]">
            Upload one or multiple PDFs (e.g. 10 technical guides) to extract text, structured tables, and complete diagrams.
          </p>
        </div>

        {selectedLabel && (
          <span className="inline-flex max-w-full items-center gap-1.5 truncate rounded border border-[#DEDCD5] bg-[#F8F7F4] px-2.5 py-1 text-xs font-medium text-[#202A33]">
            <FileText className="h-3.5 w-3.5 shrink-0 text-[#226192]" />
            <span className="truncate">{selectedLabel}</span>
          </span>
        )}
      </div>

      <div
        role="button"
        tabIndex={isUploading ? -1 : 0}
        aria-label="Upload PDF dropzone"
        onKeyDown={(e) => {
          if (!isUploading && (e.key === 'Enter' || e.key === ' ')) {
            e.preventDefault()
            inputRef.current?.click()
          }
        }}
        onDragOver={(e) => {
          e.preventDefault()
          setIsDragging(true)
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={(e) => {
          e.preventDefault()
          setIsDragging(false)
          void handleFiles(e.dataTransfer.files)
        }}
        onClick={() => !isUploading && inputRef.current?.click()}
        className={`mt-5 flex min-h-[210px] cursor-pointer flex-col items-center justify-center rounded-md border-2 border-dashed px-6 py-8 text-center transition focus:outline-none focus-visible:ring-2 focus-visible:ring-[#226192] ${
          isDragging
            ? 'border-[#226192] bg-[#226192]/5'
            : 'border-[#DEDCD5] bg-[#F8F7F4] hover:border-[#226192]/70 hover:bg-[#EAE6DE]/35'
        } ${isUploading ? 'pointer-events-none opacity-85' : ''}`}
      >
        <input
          ref={inputRef}
          type="file"
          multiple
          accept=".pdf,application/pdf"
          className="hidden"
          onChange={(e) => {
            void handleFiles(e.target.files)
            e.target.value = ''
          }}
        />

        {isUploading ? (
          <div className="w-full max-w-sm space-y-3">
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-md border border-[#DEDCD5] bg-white text-[#226192]">
              <Loader2 className="h-6 w-6 animate-spin" />
            </div>
            <p className="text-sm font-semibold text-[#202A33]">
              Uploading &amp; Processing PDFs...
            </p>
            <p className="text-xs leading-relaxed text-[#6D747A]">
              {uploadStatus ||
                'Extracting text, structured tables, diagrams, evaluating eight chunking methods, and indexing best strategy.'}
            </p>
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#DEDCD5]">
              <div className="h-full w-1/2 animate-pulse rounded-full bg-[#226192]" />
            </div>
          </div>
        ) : (
          <>
            <div className="relative flex h-14 w-14 items-center justify-center rounded-md border border-[#DEDCD5] bg-white text-[#226192]">
              <FileUp className="h-6 w-6" />
              <span
                className="absolute -right-1 -top-1 h-2.5 w-2.5 rounded-full bg-[#EF8557]"
                aria-hidden="true"
              />
            </div>

            <p className="mt-4 text-sm font-semibold text-[#202A33]">
              Drag and drop one or multiple PDFs here
            </p>
            <p className="mt-1 text-xs text-[#6D747A]">
              Supports batch PDF upload · Up to 50 MB per file · Automatic best-method selection
            </p>

            <span className="mt-4 inline-flex w-full items-center justify-center gap-2 rounded-md bg-[#226192] px-5 py-2.5 text-xs font-semibold text-white transition hover:bg-[#1a4c73] sm:w-auto">
              Browse PDF Files
            </span>
          </>
        )}
      </div>

      {uploadStatus && !isUploading && !error && (
        <div
          role="status"
          className="mt-4 flex items-start gap-2.5 rounded-md border border-[#226192]/25 bg-[#226192]/5 px-4 py-3 text-sm text-[#202A33]"
        >
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-[#226192]" />
          <span>{uploadStatus}</span>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="mt-4 flex items-start gap-2.5 rounded-md border border-[#EF8557]/50 bg-[#EF8557]/10 px-4 py-3 text-sm text-[#9c3e18]"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#EF8557]" />
          <span>{error}</span>
        </div>
      )}
    </div>
  )
}
