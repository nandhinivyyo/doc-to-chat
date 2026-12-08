import React from 'react'

interface AppLogoProps {
  onClick?: () => void
  compact?: boolean
}

export const AppLogo: React.FC<AppLogoProps> = ({ onClick, compact = false }) => {
  const content = (
    <span className="inline-flex items-center gap-2.5 text-left">
      <span
        className="relative flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-[#DEDCD5] bg-[#226192] text-white"
        aria-hidden="true"
      >
        <svg
          width="20"
          height="20"
          viewBox="0 0 24 24"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
        >
          <path
            d="M7 3.75H14.25L18.75 8.25V19.25C18.75 19.8023 18.3023 20.25 17.75 20.25H7C6.44772 20.25 6 19.8023 6 19.25V4.75C6 4.19772 6.44772 3.75 7 3.75Z"
            stroke="currentColor"
            strokeWidth="1.6"
          />
          <path d="M14 4V8.5H18.5" stroke="#EF8557" strokeWidth="1.6" strokeLinecap="round" />
          <path d="M8.75 12.25H15.25" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
          <path d="M8.75 15.5H13.25" stroke="#EF8557" strokeWidth="1.5" strokeLinecap="round" />
        </svg>
      </span>
      <span className="flex flex-col leading-tight">
        <span className="whitespace-nowrap font-display text-[16px] font-semibold tracking-tight text-[#202A33]">
          Intelligent Document Assistant
        </span>
        {!compact && (
          <span className="whitespace-nowrap text-[11px] font-medium tracking-wide text-[#6D747A]">
            Document Intelligence Platform
          </span>
        )}
      </span>
    </span>
  )

  if (!onClick) {
    return <div className="inline-flex items-center">{content}</div>
  }

  return (
    <button
      type="button"
      onClick={onClick}
      className="inline-flex items-center rounded-md focus:outline-none focus-visible:ring-2 focus-visible:ring-[#226192]"
    >
      {content}
    </button>
  )
}
