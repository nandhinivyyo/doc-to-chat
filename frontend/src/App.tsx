import { useCallback, useEffect, useRef, useState } from 'react'
import { FileUp, Loader2 } from 'lucide-react'
import { ChunkVisualizationPanel } from './components/chunks/ChunkVisualizationPanel'
import type { FeatureDestination } from './components/home/FeatureGrid'
import { AppLayout } from './components/layout/AppLayout'
import { RagChatbotPanel } from './components/RagChatbotPanel'
import { SemanticSearchPanel } from './components/SemanticSearchPanel'
import { AnalyticsPage } from './pages/AnalyticsPage'
import { DocumentsPage } from './pages/DocumentsPage'
import { HomePage } from './pages/HomePage'
import { IngestionPage } from './pages/IngestionPage'
import { PdfViewerPage } from './pages/PdfViewerPage'
import {
  getChunkingSelection,
  getDocumentClassification,
  getDocumentExtraction,
  listDocuments,
  runDocumentClassification,
  uploadDocument,
} from './services/api'
import type {
  ChunkingSelectionStatusResponse,
  ClassifiedDocumentResponse,
  DocumentExtractionResponse,
  DocumentSummary,
} from './types/document'
import type { NavSection, WorkspaceTabTarget } from './types/navigation'

const SIMPLE_SECTIONS: NavSection[] = [
  'home',
  'workspace',
  'documents',
  'chunking',
  'chat',
  'analytics',
]

function parseRouteFromHash(): { section: NavSection; viewerDocId: string | null } {
  const raw = window.location.hash.replace(/^#/, '')
  if (raw.startsWith('viewer/')) {
    const encodedId = raw.slice('viewer/'.length)
    const docId = encodedId ? decodeURIComponent(encodedId) : null
    if (docId) {
      return { section: 'viewer', viewerDocId: docId }
    }
  }
  const lower = raw.toLowerCase() as NavSection
  if (SIMPLE_SECTIONS.includes(lower)) {
    return { section: lower, viewerDocId: null }
  }
  return { section: 'home', viewerDocId: null }
}

export function App() {
  const initialRoute = parseRouteFromHash()
  const [activeSection, setActiveSection] = useState<NavSection>(initialRoute.section)
  const [viewerDocumentId, setViewerDocumentId] = useState<string | null>(initialRoute.viewerDocId)
  const [viewerInitialPage, setViewerInitialPage] = useState<number>(1)
  const [workspaceViewMode, setWorkspaceViewMode] = useState<WorkspaceTabTarget>('chunks')

  const [documents, setDocuments] = useState<DocumentSummary[]>([])
  const [activeExtraction, setActiveExtraction] =
    useState<DocumentExtractionResponse | null>(null)
  const [activeClassification, setActiveClassification] =
    useState<ClassifiedDocumentResponse | null>(null)
  const [activeSelection, setActiveSelection] =
    useState<ChunkingSelectionStatusResponse | null>(null)

  const [isUploading, setIsUploading] = useState(false)
  const [isLoadingExtraction, setIsLoadingExtraction] = useState(false)
  const [isClassifying, setIsClassifying] = useState(false)
  const [uploadStatus, setUploadStatus] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const uploadSectionRef = useRef<HTMLDivElement | null>(null)

  const navigateTo = useCallback((section: NavSection, docIdForViewer?: string | null) => {
    setActiveSection(section)
    if (section === 'viewer' && docIdForViewer) {
      setViewerDocumentId(docIdForViewer)
      window.history.replaceState(null, '', `#viewer/${encodeURIComponent(docIdForViewer)}`)
    } else {
      window.history.replaceState(null, '', `#${section}`)
    }
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }, [])

  const loadDocumentDetails = useCallback(async (documentId: string) => {
    setIsLoadingExtraction(true)
    setError(null)
    try {
      const [extractionData, classifiedData, selectionData] = await Promise.all([
        getDocumentExtraction(documentId),
        getDocumentClassification(documentId),
        getChunkingSelection(documentId).catch(() => null),
      ])
      setActiveExtraction(extractionData)
      setActiveClassification(classifiedData)
      setActiveSelection(selectionData)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load document details.')
    } finally {
      setIsLoadingExtraction(false)
    }
  }, [])

  useEffect(() => {
    const onHashChange = () => {
      const next = parseRouteFromHash()
      setActiveSection(next.section)
      if (next.section === 'viewer' && next.viewerDocId) {
        setViewerDocumentId(next.viewerDocId)
        void loadDocumentDetails(next.viewerDocId)
      }
    }
    window.addEventListener('hashchange', onHashChange)
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [loadDocumentDetails])

  useEffect(() => {
    const init = async () => {
      try {
        const docs = await listDocuments()
        setDocuments(docs)
        const targetId =
          initialRoute.viewerDocId &&
          docs.some((d) => d.document_id === initialRoute.viewerDocId)
            ? initialRoute.viewerDocId
            : docs[0]?.document_id

        if (targetId) {
          await loadDocumentDetails(targetId)
        }
      } catch {
        // Backend may still be starting up; user can upload when ready
      }
    }
    void init()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loadDocumentDetails])

  const handleUpload = async (files: File[]) => {
    const pdfQueue = files.filter((f) => f.name.toLowerCase().endsWith('.pdf') || f.type === 'application/pdf')
    if (pdfQueue.length === 0) {
      setError('Please select one or more valid .pdf files.')
      return
    }

    setIsUploading(true)
    setError(null)
    setUploadStatus(null)

    const processed: DocumentSummary[] = []
    const failedNames: string[] = []

    try {
      for (let i = 0; i < pdfQueue.length; i++) {
        const file = pdfQueue[i]
        setUploadStatus(
          pdfQueue.length > 1
            ? `Processing PDF ${i + 1} of ${pdfQueue.length}: ${file.name}...`
            : `Processing ${file.name}...`,
        )
        try {
          const summary = await uploadDocument(file)
          processed.push(summary)
          setDocuments((prev) => [
            summary,
            ...prev.filter((d) => d.document_id !== summary.document_id),
          ])
        } catch (fileErr) {
          failedNames.push(
            `${file.name} (${fileErr instanceof Error ? fileErr.message : 'failed'})`,
          )
        }
      }

      if (processed.length > 0) {
        const lastDoc = processed[processed.length - 1]
        await loadDocumentDetails(lastDoc.document_id)
        if (processed.length === 1) {
          setUploadStatus(
            `Processed '${lastDoc.document}' (${lastDoc.total_pages} pages, ${lastDoc.text_items} text items, ${lastDoc.tables} tables, ${lastDoc.images} images). Best chunking method selected automatically.`,
          )
        } else {
          setUploadStatus(
            `Processed ${processed.length} PDF documents successfully. Each document has been evaluated and indexed automatically.`,
          )
        }
      }

      if (failedNames.length > 0) {
        setError(`Failed to process: ${failedNames.join('; ')}`)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Upload failed.')
    } finally {
      setIsUploading(false)
    }
  }

  const handleReclassify = async () => {
    if (!activeExtraction) return
    setIsClassifying(true)
    setError(null)
    try {
      const updated = await runDocumentClassification(activeExtraction.summary.document_id)
      setActiveClassification(updated)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Classification failed.')
    } finally {
      setIsClassifying(false)
    }
  }

  const handleUploadActionFromAnywhere = () => {
    setActiveSection('workspace')
    window.history.replaceState(null, '', '#workspace')
    window.setTimeout(() => {
      uploadSectionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }, 60)
  }

  const handleOpenDocumentInWorkspace = (documentId: string) => {
    void loadDocumentDetails(documentId)
    navigateTo('workspace')
  }

  const handleOpenPdfViewer = (documentId: string) => {
    setViewerInitialPage(1)
    void loadDocumentDetails(documentId)
    navigateTo('viewer', documentId)
  }

  const handleOpenPdfAtPage = (documentId: string, pageNumber?: number) => {
    setViewerInitialPage(pageNumber && pageNumber > 0 ? pageNumber : 1)
    void loadDocumentDetails(documentId)
    navigateTo('viewer', documentId)
  }

  const handleSelectGlobalDocument = (documentId: string) => {
    void loadDocumentDetails(documentId)
    if (activeSection === 'viewer') {
      navigateTo('viewer', documentId)
    }
  }

  const handleSelectFeature = (dest: FeatureDestination) => {
    if (dest.workspaceTab) {
      setWorkspaceViewMode(dest.workspaceTab)
    }
    navigateTo(dest.section)
  }

  const handleExploreChunks = () => {
    navigateTo('chunking')
    window.setTimeout(() => {
      document.getElementById('chunk-explorer')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }, 80)
  }

  const handleOpenSemanticSearch = () => {
    navigateTo('chat')
    window.setTimeout(() => {
      document.getElementById('semantic-search')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }, 80)
  }

  const handleViewTablesAndImagesFromViewer = () => {
    setWorkspaceViewMode('classified')
    navigateTo('workspace')
    window.setTimeout(() => {
      document.getElementById('workspace-inspector')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }, 100)
  }

  const activeDocId = activeExtraction?.summary.document_id ?? documents[0]?.document_id ?? null
  const currentViewerId = viewerDocumentId ?? activeDocId
  const currentViewerSummary =
    documents.find((d) => d.document_id === currentViewerId) ??
    (activeExtraction?.summary.document_id === currentViewerId ? activeExtraction.summary : null)

  const renderEmptyDocumentPrompt = (title: string, subtitle: string) => (
    <div className="rounded-lg border border-[#DEDCD5] bg-[#F8F7F4] p-12 text-center">
      <h1 className="font-display text-2xl font-semibold text-[#202A33]">{title}</h1>
      <p className="mt-2 text-sm text-[#6D747A]">{subtitle}</p>
      <button
        type="button"
        onClick={handleUploadActionFromAnywhere}
        className="mt-5 inline-flex items-center gap-2 rounded-md bg-[#226192] px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-[#1a4c73]"
      >
        <FileUp className="h-4 w-4" />
        Upload Your Document
      </button>
    </div>
  )

  return (
    <AppLayout
      activeSection={activeSection}
      onNavigate={(sec) => navigateTo(sec)}
      documents={documents}
      activeDocumentId={activeDocId}
      onSelectDocument={handleSelectGlobalDocument}
    >
      {activeSection === 'home' && (
        <HomePage
          documents={documents}
          onUploadDocument={handleUploadActionFromAnywhere}
          onExploreWorkspace={() => navigateTo('workspace')}
          onOpenDocument={handleOpenPdfViewer}
          onNavigateFeature={handleSelectFeature}
          onViewAllDocuments={() => navigateTo('documents')}
        />
      )}

      {activeSection === 'workspace' && (
        <IngestionPage
          documents={documents}
          activeExtraction={activeExtraction}
          activeClassification={activeClassification}
          activeSelection={activeSelection}
          viewMode={workspaceViewMode}
          onViewModeChange={setWorkspaceViewMode}
          onSelectDocument={handleSelectGlobalDocument}
          onUpload={handleUpload}
          onReclassify={handleReclassify}
          onExploreChunks={handleExploreChunks}
          onCompareMethods={() => navigateTo('chunking')}
          onOpenSemanticSearch={handleOpenSemanticSearch}
          onChatWithDocument={() => navigateTo('chat')}
          isUploading={isUploading}
          isLoadingExtraction={isLoadingExtraction}
          isClassifying={isClassifying}
          uploadStatus={uploadStatus}
          error={error}
          uploadSectionRef={uploadSectionRef}
        />
      )}

      {activeSection === 'documents' && (
        <DocumentsPage
          documents={documents}
          activeDocumentId={activeDocId}
          isUploading={isUploading}
          onOpenViewer={handleOpenPdfViewer}
          onOpenWorkspace={handleOpenDocumentInWorkspace}
          onUploadDocument={handleUploadActionFromAnywhere}
        />
      )}

      {activeSection === 'viewer' &&
        (currentViewerId ? (
          <PdfViewerPage
            documentId={currentViewerId}
            documents={documents}
            summary={currentViewerSummary}
            extraction={
              activeExtraction?.summary.document_id === currentViewerId ? activeExtraction : null
            }
            classification={
              activeClassification?.document_id === currentViewerId ? activeClassification : null
            }
            onBackToDocuments={() => navigateTo('documents')}
            onSwitchDocument={handleOpenPdfViewer}
            onAskAi={() => navigateTo('chat')}
            onExploreChunks={handleExploreChunks}
            onCompareMethods={() => navigateTo('chunking')}
            onViewTablesAndImages={handleViewTablesAndImagesFromViewer}
            initialPage={viewerInitialPage}
          />
        ) : (
          renderEmptyDocumentPrompt(
            'No PDF Selected',
            'Upload or select a PDF document from My Documents to view it.',
          )
        ))}

      {activeSection === 'chunking' && (
        <div className="space-y-6">
          {isLoadingExtraction ? (
            <div className="flex items-center justify-center gap-2 rounded-lg border border-[#DEDCD5] bg-white py-12 text-sm text-[#6D747A]">
              <Loader2 className="h-5 w-5 animate-spin text-[#226192]" />
              <span>Loading document chunking studio...</span>
            </div>
          ) : activeExtraction ? (
            <ChunkVisualizationPanel
              documentId={activeExtraction.summary.document_id}
              documentName={activeExtraction.summary.document}
              showStudioHeader
              onSelectionChange={setActiveSelection}
            />
          ) : (
            renderEmptyDocumentPrompt(
              'No Document Loaded',
              'Upload a PDF document first to evaluate and inspect its chunking strategies.',
            )
          )}
        </div>
      )}

      {activeSection === 'chat' && (
        <div className="space-y-6">
          {isLoadingExtraction ? (
            <div className="flex items-center justify-center gap-2 rounded-lg border border-[#DEDCD5] bg-white py-12 text-sm text-[#6D747A]">
              <Loader2 className="h-5 w-5 animate-spin text-[#226192]" />
              <span>Loading conversational workspace...</span>
            </div>
          ) : activeExtraction ? (
            <div className="space-y-6">
              <RagChatbotPanel
                documentId={activeExtraction.summary.document_id}
                documentName={activeExtraction.summary.document}
                totalDocumentsCount={documents.length}
                activeSelection={activeSelection}
                summary={activeExtraction.summary}
                extraction={activeExtraction}
                classification={activeClassification}
                onOpenPdfAtPage={(pageNumber, targetDocId) =>
                  handleOpenPdfAtPage(
                    targetDocId || activeExtraction.summary.document_id,
                    pageNumber,
                  )
                }
                onOpenChunkingStudio={() => navigateTo('chunking')}
                onExploreExtractedContent={handleViewTablesAndImagesFromViewer}
              />
              <div id="semantic-search">
                <SemanticSearchPanel
                  documentId={activeExtraction.summary.document_id}
                  documentName={activeExtraction.summary.document}
                  activeSelection={activeSelection}
                />
              </div>
            </div>
          ) : (
            renderEmptyDocumentPrompt(
              'Start by Uploading a PDF',
              'Upload a document in the Workspace to run semantic search and grounded AI chat.',
            )
          )}
        </div>
      )}

      {activeSection === 'analytics' && (
        <AnalyticsPage
          documents={documents}
          extraction={activeExtraction}
          activeSelection={activeSelection}
          isLoadingDocument={isLoadingExtraction}
          onSelectDocument={handleSelectGlobalDocument}
          onOpenChunkingStudio={() => navigateTo('chunking')}
          onUploadDocument={handleUploadActionFromAnywhere}
        />
      )}
    </AppLayout>
  )
}

export default App
