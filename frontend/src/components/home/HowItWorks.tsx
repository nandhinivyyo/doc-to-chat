import React from 'react'
import { FileUp, GitCompare, MessageSquareText, ScanSearch } from 'lucide-react'

const WORKFLOW_STEPS = [
  {
    number: '01',
    title: 'Upload',
    description: 'Upload your PDF documents.',
    icon: FileUp,
  },
  {
    number: '02',
    title: 'Understand',
    description: 'Extract text, tables and images.',
    icon: ScanSearch,
  },
  {
    number: '03',
    title: 'Analyze',
    description: 'Compare eight chunking methods and identify the best-performing strategy.',
    icon: GitCompare,
  },
  {
    number: '04',
    title: 'Interact',
    description: 'Ask questions and retrieve grounded answers from your documents.',
    icon: MessageSquareText,
  },
]

export const HowItWorks: React.FC = () => {
  return (
    <section aria-label="How It Works" className="space-y-6">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#226192]">
            Workflow
          </p>
          <h2 className="mt-1 font-display text-2xl font-semibold text-[#202A33] sm:text-3xl">
            How It Works
          </h2>
        </div>
        <p className="max-w-md text-sm text-[#6D747A]">
          Four structured stages take every technical PDF from raw pages to verified answers.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {WORKFLOW_STEPS.map((step) => {
          const Icon = step.icon
          return (
            <div
              key={step.number}
              className="flex flex-col justify-between rounded-lg border border-[#DEDCD5] bg-white p-6"
            >
              <div>
                <div className="flex items-center justify-between">
                  <span className="font-display text-2xl font-semibold text-[#EF8557]">
                    {step.number}
                  </span>
                  <span className="inline-flex h-9 w-9 items-center justify-center rounded-md bg-[#F8F7F4] text-[#226192]">
                    <Icon className="h-4 w-4" />
                  </span>
                </div>
                <h3 className="mt-5 text-base font-semibold text-[#202A33]">{step.title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-[#6D747A]">
                  {step.description}
                </p>
              </div>
            </div>
          )
        })}
      </div>
    </section>
  )
}
