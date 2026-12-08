import { useEffect, useRef, useState } from 'react'
import {
  AlertCircle,
  Loader2,
  MessageSquarePlus,
  PanelRightClose,
  PanelRightOpen,
  RotateCcw,
  Send,
  Sparkles,
  Trash2,
} from 'lucide-react'
import { chatAcrossDocuments, chatWithDocument } from '../services/api'
import type {
  ChunkingSelectionStatusResponse,
  ClassifiedDocumentResponse,
  DocumentExtractionResponse,
  DocumentSummary,
  RagImageAttachment,
  RagSourceReference,
  RagTableAttachment,
} from '../types/document'
import { MarkdownMessage } from './MarkdownMessage'
import { RagImageGallery } from './RagImageGallery'
import { RagTableCard } from './RagTableCard'
import { ChatSourceReferences } from './chat/ChatSourceReferences'
import { ChatWelcomeState } from './chat/ChatWelcomeState'
import { DocumentContextSidebar } from './chat/DocumentContextSidebar'

interface UiChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  sources?: RagSourceReference[]
  images?: RagImageAttachment[]
  tables?: RagTableAttachment[]
  retrievedChunksCount?: number
  activeMethod?: string | null
  error?: boolean
  failedQuestion?: string
}

export interface RagChatbotPanelProps {
  documentId: string
  documentName: string
  totalDocumentsCount?: number
  activeSelection?: ChunkingSelectionStatusResponse | null
  summary?: DocumentSummary | null
  extraction?: DocumentExtractionResponse | null
  classification?: ClassifiedDocumentResponse | null
  defaultTopK?: number
  autoExpandSources?: boolean
  onOpenPdfAtPage?: (pageNumber?: number, targetDocumentId?: string) => void
  onOpenChunkingStudio?: () => void
  onExploreExtractedContent?: () => void
}

function isOutOfDocumentRefusal(answer: string): boolean {
  const lower = answer.trim().toLowerCase()
  return (
    lower.includes('could not find the answer in the provided document') ||
    lower.includes('could not find information about') ||
    lower.includes('not found in the provided document') ||
    lower.includes('not mentioned in the provided document') ||
    lower.includes('no information in the provided document') ||
    lower.includes('does not contain information about')
  )
}

export function RagChatbotPanel({
  documentId,
  documentName,
  totalDocumentsCount = 1,
  activeSelection = null,
  summary = null,
  extraction = null,
  classification = null,
  defaultTopK = 5,
  autoExpandSources = false,
  onOpenPdfAtPage,
  onOpenChunkingStudio,
  onExploreExtractedContent,
}: RagChatbotPanelProps) {
  const [messages, setMessages] = useState<UiChatMessage[]>([])
  const [input, setInput] = useState('')
  const [topK, setTopK] = useState<number>(defaultTopK)
  const [searchAllDocs, setSearchAllDocs] = useState<boolean>(false)

  useEffect(() => {
    setTopK(defaultTopK)
  }, [defaultTopK])
  const [isLoading, setIsLoading] = useState(false)
  const [isSidebarOpen, setIsSidebarOpen] = useState(true)
  const [isMobileDrawerOpen, setIsMobileDrawerOpen] = useState(false)
  const [showClearConfirm, setShowClearConfirm] = useState(false)
  const messagesEndRef = useRef<HTMLDivElement | null>(null)
  const textareaRef = useRef<HTMLTextAreaElement | null>(null)

  useEffect(() => {
    setMessages([])
    setInput('')
    setShowClearConfirm(false)
    setIsMobileDrawerOpen(false)
  }, [documentId])

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, isLoading])

  const sendQuestion = async (rawQuestion: string) => {
    const trimmed = rawQuestion.trim()
    if (!trimmed || isLoading) return

    setShowClearConfirm(false)

    const userMsg: UiChatMessage = {
      id: `user-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      role: 'user',
      content: trimmed,
    }

    setMessages((prev) => [...prev, userMsg])
    setInput('')
    setIsLoading(true)

    try {
      const response =
        searchAllDocs && totalDocumentsCount > 1
          ? await chatAcrossDocuments({
              query: trimmed,
              top_k: topK,
              search_all_documents: true,
            })
          : await chatWithDocument(documentId, {
              query: trimmed,
              top_k: topK,
            })

      const hideSources =
        isOutOfDocumentRefusal(response.answer) &&
        (!response.tables || response.tables.length === 0) &&
        (!response.images || response.images.length === 0)

      const assistantMsg: UiChatMessage = {
        id: `assistant-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
        role: 'assistant',
        content: response.answer,
        sources: hideSources ? [] : response.sources,
        images: response.images,
        tables: response.tables,
        retrievedChunksCount: response.retrieved_chunks,
        activeMethod:
          searchAllDocs && totalDocumentsCount > 1
            ? 'Per-document Best Method'
            : response.active_chunking_method ||
              activeSelection?.selected_method_label ||
              activeSelection?.selected_method ||
              null,
      }

      setMessages((prev) => [...prev, assistantMsg])
    } catch (err) {
      const message =
        err instanceof Error ? err.message : 'Unable to generate an answer right now.'

      const errorMsg: UiChatMessage = {
        id: `error-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
        role: 'assistant',
        content: message,
        error: true,
        failedQuestion: trimmed,
      }
      setMessages((prev) => [...prev, errorMsg])
    } finally {
      setIsLoading(false)
      textareaRef.current?.focus()
    }
  }

  const handleRetry = (failedQuestion?: string) => {
    if (!failedQuestion || isLoading) return
    void sendQuestion(failedQuestion)
  }

  const resetConversation = () => {
    setMessages([])
    setInput('')
    setShowClearConfirm(false)
    textareaRef.current?.focus()
  }

  const handleRequestClear = () => {
    resetConversation()
  }

  const handleKeyDown = (event: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      void sendQuestion(input)
    }
  }

  const activeMethodDisplay =
    activeSelection?.selected_method_label ||
    activeSelection?.selected_method ||
    'Structure-Based'

  return (
    <section className="overflow-hidden rounded-xl border border-[#DEDCD5] bg-white shadow-sm">
      {/* Header */}
      <header className="border-b border-[#DEDCD5] bg-[#F8F7F4] px-4 py-4 sm:px-6">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
          <div className="min-w-0">
            <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#226192]">
              Conversational Intelligence
            </p>
            <h1 className="mt-1 font-display text-2xl font-semibold text-[#202A33] sm:text-3xl">
              AI Document Assistant
            </h1>
            <p className="mt-1 text-sm text-[#6D747A]">
              Ask questions, explore insights and discover information inside your documents.
            </p>

            {/* Context Status Pills */}
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <span
                className="inline-flex max-w-full items-center gap-1.5 rounded-md border border-[#DEDCD5] bg-white px-2.5 py-1 text-xs font-medium text-[#202A33]"
                title={documentName}
              >
                <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-[#1F6E58]" />
                <span className="truncate max-w-[210px] sm:max-w-[320px]">{documentName}</span>
              </span>

              <span className="inline-flex items-center rounded-md bg-[#E8F2EE] px-2.5 py-1 text-[11px] font-semibold text-[#1F6E58]">
                Ready for Q&amp;A
              </span>

              <span className="inline-flex items-center gap-1 rounded-md border border-[#C6DCEB] bg-[#EEF5FA] px-2.5 py-1 text-[11px] font-semibold text-[#226192]">
                <Sparkles className="h-3 w-3 shrink-0" />
                <span>
                  {searchAllDocs && totalDocumentsCount > 1
                    ? 'Scope: All Uploaded PDFs'
                    : `Method: ${activeMethodDisplay}`}
                </span>
              </span>

              {totalDocumentsCount > 1 && (
                <div className="inline-flex items-center rounded-md border border-[#DEDCD5] bg-white p-0.5 text-[11px] font-semibold">
                  <button
                    type="button"
                    onClick={() => setSearchAllDocs(false)}
                    className={`rounded px-2 py-0.5 transition ${
                      !searchAllDocs
                        ? 'bg-[#226192] text-white'
                        : 'text-[#6D747A] hover:text-[#202A33]'
                    }`}
                  >
                    Current PDF
                  </button>
                  <button
                    type="button"
                    onClick={() => setSearchAllDocs(true)}
                    className={`rounded px-2 py-0.5 transition ${
                      searchAllDocs
                        ? 'bg-[#226192] text-white'
                        : 'text-[#6D747A] hover:text-[#202A33]'
                    }`}
                  >
                    All PDFs ({totalDocumentsCount})
                  </button>
                </div>
              )}
            </div>
          </div>

          {/* Header Actions */}
          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={resetConversation}
              disabled={isLoading || messages.length === 0}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[#DEDCD5] bg-white px-3 py-1.5 text-xs font-medium text-[#202A33] transition-colors hover:border-[#226192] hover:text-[#226192] disabled:cursor-not-allowed disabled:opacity-45"
            >
              <MessageSquarePlus className="h-3.5 w-3.5" />
              <span>New Chat</span>
            </button>

            <button
              type="button"
              onClick={handleRequestClear}
              disabled={isLoading || messages.length === 0}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[#DEDCD5] bg-white px-3 py-1.5 text-xs font-medium text-[#6D747A] transition-colors hover:border-[#EF8557] hover:text-[#C5542B] disabled:cursor-not-allowed disabled:opacity-45"
            >
              <Trash2 className="h-3.5 w-3.5" />
              <span>Clear Chat</span>
            </button>

            {/* Desktop Sidebar Toggle */}
            <button
              type="button"
              onClick={() => setIsSidebarOpen((prev) => !prev)}
              aria-label={isSidebarOpen ? 'Hide document context' : 'Show document context'}
              className="hidden lg:inline-flex items-center gap-1.5 rounded-lg border border-[#DEDCD5] bg-white px-3 py-1.5 text-xs font-medium text-[#202A33] transition-colors hover:border-[#226192] hover:text-[#226192]"
            >
              {isSidebarOpen ? (
                <>
                  <PanelRightClose className="h-3.5 w-3.5 text-[#226192]" />
                  <span>Hide Context</span>
                </>
              ) : (
                <>
                  <PanelRightOpen className="h-3.5 w-3.5 text-[#226192]" />
                  <span>Show Context</span>
                </>
              )}
            </button>

            {/* Mobile Drawer Toggle */}
            <button
              type="button"
              onClick={() => setIsMobileDrawerOpen(true)}
              aria-label="Open document context drawer"
              className="inline-flex lg:hidden items-center gap-1.5 rounded-lg border border-[#DEDCD5] bg-white px-3 py-1.5 text-xs font-medium text-[#202A33] transition-colors hover:border-[#226192] hover:text-[#226192]"
            >
              <PanelRightOpen className="h-3.5 w-3.5 text-[#226192]" />
              <span>Document Context</span>
            </button>
          </div>
        </div>
      </header>

      {/* Main Split Body */}
      <div className="relative flex min-h-[540px] lg:min-h-[600px] min-w-0">
        {/* Conversation Column */}
        <div className="flex min-w-0 flex-1 flex-col bg-white">
          <div className="flex-1 space-y-5 overflow-y-auto px-4 py-5 sm:px-6 min-w-0">
            {messages.length === 0 ? (
              <ChatWelcomeState
                documentName={documentName}
                extraction={extraction}
                classification={classification}
                onSelectSuggestion={(question) => void sendQuestion(question)}
              />
            ) : (
              messages.map((msg) =>
                msg.role === 'user' ? (
                  <div key={msg.id} className="flex justify-end">
                    <div className="max-w-[85%] sm:max-w-[75%] rounded-2xl rounded-br-sm bg-[#226192] px-4 py-2.5 text-sm leading-relaxed text-white shadow-sm">
                      <p className="whitespace-pre-wrap break-words">{msg.content}</p>
                    </div>
                  </div>
                ) : (
                  <div key={msg.id} className="flex justify-start min-w-0">
                    <div className="w-full max-w-full min-w-0 space-y-3 rounded-2xl rounded-tl-sm border border-[#DEDCD5] bg-[#FAF9F6] px-4 py-3.5 sm:px-5">
                      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EAE7DF] pb-2">
                        <div className="flex items-center gap-2">
                          <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-[#226192] text-[10px] font-bold text-white">
                            AI
                          </span>
                          <span className="text-xs font-semibold text-[#202A33]">
                            AI Document Assistant
                          </span>
                        </div>

                        {msg.activeMethod && !msg.error && (
                          <span className="text-[11px] font-medium text-[#6D747A]">
                            {msg.activeMethod}
                            {typeof msg.retrievedChunksCount === 'number'
                              ? ` · ${msg.retrievedChunksCount} chunks retrieved`
                              : ''}
                          </span>
                        )}
                      </div>

                      {msg.error ? (
                        <div className="rounded-lg border border-[#F1BFA9] bg-[#FFF6F2] p-3.5 text-sm text-[#8F3D1E]">
                          <div className="flex items-start gap-2.5">
                            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#EF8557]" />
                            <div className="min-w-0 flex-1 space-y-2">
                              <p className="font-medium">Unable to complete response</p>
                              <p className="text-xs leading-relaxed text-[#7A3B23]">
                                {msg.content}
                              </p>
                              {msg.failedQuestion && (
                                <button
                                  type="button"
                                  onClick={() => handleRetry(msg.failedQuestion)}
                                  className="inline-flex items-center gap-1.5 rounded-md border border-[#EF8557] bg-white px-2.5 py-1 text-xs font-semibold text-[#C5542B] transition-colors hover:bg-[#FFF0E8]"
                                >
                                  <RotateCcw className="h-3.5 w-3.5" />
                                  <span>Retry Question</span>
                                </button>
                              )}
                            </div>
                          </div>
                        </div>
                      ) : (
                        <>
                          <MarkdownMessage content={msg.content} />

                          {msg.tables && msg.tables.length > 0 && (
                            <div className="space-y-3 pt-1 min-w-0">
                              {msg.tables.map((table) => (
                                <RagTableCard key={table.table_id} table={table} />
                              ))}
                            </div>
                          )}

                          {msg.images && msg.images.length > 0 && (
                            <div className="pt-1 min-w-0">
                              <RagImageGallery images={msg.images} />
                            </div>
                          )}

                          {msg.sources && msg.sources.length > 0 && (
                            <ChatSourceReferences
                              sources={msg.sources}
                              onOpenPdfAtPage={onOpenPdfAtPage}
                              defaultExpanded={autoExpandSources}
                            />
                          )}
                        </>
                      )}
                    </div>
                  </div>
                ),
              )
            )}

            {isLoading && (
              <div className="flex justify-start">
                <div className="inline-flex items-center gap-2.5 rounded-2xl rounded-tl-sm border border-[#DEDCD5] bg-[#FAF9F6] px-4 py-3 text-xs font-medium text-[#6D747A]">
                  <Loader2 className="h-4 w-4 animate-spin text-[#226192]" />
                  <span>Analyzing document chunks, tables, and visuals...</span>
                </div>
              </div>
            )}

            <div ref={messagesEndRef} />
          </div>

          {/* Inline Clear Confirmation */}
          {showClearConfirm && (
            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#DEDCD5] bg-[#FFF8F4] px-4 py-2.5 text-xs sm:px-6">
              <span className="font-medium text-[#202A33]">
                Clear the current conversation history?
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setShowClearConfirm(false)}
                  className="rounded-md border border-[#DEDCD5] bg-white px-2.5 py-1 font-medium text-[#6D747A] hover:text-[#202A33]"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={resetConversation}
                  className="rounded-md bg-[#EF8557] px-2.5 py-1 font-semibold text-white hover:bg-[#DC7244]"
                >
                  Confirm Clear
                </button>
              </div>
            </div>
          )}

          {/* Sticky Composer */}
          <div className="border-t border-[#DEDCD5] bg-[#F8F7F4] px-4 py-3.5 sm:px-6">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs text-[#6D747A]">
              <div className="flex items-center gap-2">
                <label htmlFor="rag-top-k-select" className="font-medium text-[#202A33]">
                  Top-K Context:
                </label>
                <select
                  id="rag-top-k-select"
                  value={topK}
                  onChange={(e) => setTopK(Number(e.target.value))}
                  disabled={isLoading}
                  className="rounded-md border border-[#DEDCD5] bg-white px-2 py-1 text-xs font-medium text-[#202A33] focus:border-[#226192] focus:outline-none"
                >
                  <option value={3}>3 chunks</option>
                  <option value={5}>5 chunks (Default)</option>
                  <option value={10}>10 chunks</option>
                </select>
              </div>

              <span className="hidden sm:inline text-[11px] text-[#6D747A]">
                Enter to send · Shift+Enter for new line
              </span>
            </div>

            <div className="flex items-end gap-2.5">
              <textarea
                ref={textareaRef}
                rows={2}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={handleKeyDown}
                placeholder="Ask a question about this document, request a table, or explore an exhibit..."
                disabled={isLoading}
                className="min-w-0 flex-1 resize-none rounded-xl border border-[#DEDCD5] bg-white px-3.5 py-2.5 text-sm text-[#202A33] placeholder-[#8A9197] focus:border-[#226192] focus:outline-none disabled:bg-[#F3F1EC]"
              />
              <button
                type="button"
                onClick={() => void sendQuestion(input)}
                disabled={isLoading || !input.trim()}
                aria-label="Send question"
                className="inline-flex h-10 shrink-0 items-center gap-1.5 rounded-xl bg-[#226192] px-4 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-[#1B4E75] disabled:cursor-not-allowed disabled:opacity-45"
              >
                {isLoading ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Send className="h-4 w-4" />
                )}
                <span className="hidden sm:inline">Send</span>
              </button>
            </div>
          </div>
        </div>

        {/* Desktop Collapsible Document Context Sidebar */}
        {isSidebarOpen && (
          <aside className="hidden w-80 shrink-0 border-l border-[#DEDCD5] bg-[#F8F7F4] p-4 lg:block">
            <DocumentContextSidebar
              summary={summary}
              extraction={extraction}
              classification={classification}
              activeSelection={activeSelection}
              onOpenPdf={() => onOpenPdfAtPage?.()}
              onOpenChunkingStudio={() => onOpenChunkingStudio?.()}
              onExploreExtractedContent={() => onExploreExtractedContent?.()}
            />
          </aside>
        )}

        {/* Mobile Context Drawer Overlay */}
        {isMobileDrawerOpen && (
          <div className="fixed inset-0 z-50 flex justify-end lg:hidden">
            <div
              className="fixed inset-0 bg-[#202A33]/40 backdrop-blur-[1px]"
              onClick={() => setIsMobileDrawerOpen(false)}
              aria-hidden="true"
            />
            <div className="relative z-10 h-full w-full max-w-xs overflow-y-auto border-l border-[#DEDCD5] bg-[#F8F7F4] p-4 shadow-xl">
              <DocumentContextSidebar
                summary={summary}
                extraction={extraction}
                classification={classification}
                activeSelection={activeSelection}
                onOpenPdf={() => {
                  setIsMobileDrawerOpen(false)
                  onOpenPdfAtPage?.()
                }}
                onOpenChunkingStudio={() => {
                  setIsMobileDrawerOpen(false)
                  onOpenChunkingStudio?.()
                }}
                onExploreExtractedContent={() => {
                  setIsMobileDrawerOpen(false)
                  onExploreExtractedContent?.()
                }}
                onCloseMobileDrawer={() => setIsMobileDrawerOpen(false)}
              />
            </div>
          </div>
        )}
      </div>
    </section>
  )
}
