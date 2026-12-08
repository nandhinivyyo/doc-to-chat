import React from 'react'
import type { DocumentSummary } from '../types/document'
import { FeatureGrid, type FeatureDestination } from '../components/home/FeatureGrid'
import { HeroSection } from '../components/home/HeroSection'
import { HowItWorks } from '../components/home/HowItWorks'
import { RecentDocuments } from '../components/home/RecentDocuments'

interface HomePageProps {
  documents: DocumentSummary[]
  onUploadDocument: () => void
  onExploreWorkspace: () => void
  onOpenDocument: (documentId: string) => void
  onNavigateFeature: (dest: FeatureDestination) => void
  onViewAllDocuments: () => void
}

export const HomePage: React.FC<HomePageProps> = ({
  documents,
  onUploadDocument,
  onExploreWorkspace,
  onOpenDocument,
  onNavigateFeature,
  onViewAllDocuments,
}) => {
  return (
    <div className="space-y-14 lg:space-y-16">
      <HeroSection
        onUploadDocument={onUploadDocument}
        onExploreWorkspace={onExploreWorkspace}
        documentCount={documents.length}
        latestDocument={documents[0]}
      />

      <HowItWorks />

      <FeatureGrid onSelectFeature={onNavigateFeature} />

      <RecentDocuments
        documents={documents}
        onOpenDocument={onOpenDocument}
        onUploadPdf={onUploadDocument}
        onViewAllDocuments={onViewAllDocuments}
      />
    </div>
  )
}
